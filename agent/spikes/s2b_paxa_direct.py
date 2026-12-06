"""Spike S2b — Paxa TTS called directly (no TokenMe): HTTP streaming and WS /v1/tts/live.

Free tier = 10 requests/min, 1 concurrent, so every call is spaced by GAP_S.

    uv run python -m spikes.s2b_paxa_direct
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import time

import aiohttp
import websockets
from dotenv import load_dotenv

from spikes.common import now_ms

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
KEY = os.environ["PAXA_API_KEY"]
GAP_S = 7.0
MODEL, VOICE = "paxa-tts-flash-v2", "kaprao"
PHRASES = [
    "ได้ครับ",
    "พรุ่งนี้คุณมีประชุมสองนัดครับ",
    "เดี๋ยวผมเช็คปฏิทินให้สักครู่ครับ",
    "วันศุกร์ช่วงบ่ายว่างตั้งแต่บ่ายสองถึงบ่ายสี่ครับ",
    "ผมส่งอีเมลถึงพี่บอสเรียบร้อยแล้วครับ",
    "เปิด Google Calendar แล้วดูตารางสัปดาห์หน้าครับ",
]
AUTH = {"Authorization": f"Bearer {KEY}"}


async def http_stream(session: aiohttp.ClientSession, text: str, fmt: str):
    body = {"text": text, "voice": VOICE, "model": MODEL, "format": fmt, "stream": True}
    if fmt == "pcm":
        body["sample_rate"] = 24000
    t0 = now_ms()
    async with session.post("https://api.paxalabs.com/v1/tts", json=body, headers=AUTH) as r:
        t_headers = now_ms() - t0
        if r.status != 200:
            return {"error": f"{r.status} {(await r.text())[:120]}"}
        first = None
        total = 0
        async for chunk in r.content.iter_any():
            if chunk and first is None:
                first = now_ms() - t0
            total += len(chunk)
        return {"headers_ms": t_headers, "first_byte_ms": first, "total_ms": now_ms() - t0, "bytes": total}


async def ws_legs(texts: list[str]):
    out = []
    async with websockets.connect("wss://api.paxalabs.com/v1/tts/live", additional_headers=AUTH, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "model": MODEL, "voice": VOICE, "format": "pcm", "sample_rate": 24000}))
        started = json.loads(await ws.recv())
        if started.get("type") != "started":
            return [{"error": str(started)[:160]}]
        for text in texts:
            await ws.send(json.dumps({"type": "text", "text": text}))
            t0 = now_ms()
            await ws.send(json.dumps({"type": "flush"}))
            first = None
            while True:
                m = await asyncio.wait_for(ws.recv(), timeout=30)
                if isinstance(m, bytes):
                    first = first or now_ms() - t0
                    continue
                ev = json.loads(m)
                if ev.get("type") == "flushed":
                    break
                if ev.get("type") == "error":
                    out.append({"error": str(ev)[:160]})
                    break
            else:
                continue
            if not out or "error" not in out[-1]:
                out.append({"first_audio_ms": first, "total_ms": now_ms() - t0})
            await asyncio.sleep(GAP_S)
        await ws.send(json.dumps({"type": "end"}))
    return out


def stats(label: str, vals: list[float]) -> None:
    if not vals:
        print(f"{label}: no successful requests")
        return
    s = sorted(vals)
    print(f"{label}: median {statistics.median(s):.0f} ms · min {s[0]:.0f} · max {s[-1]:.0f} · n={len(s)}")


async def main() -> None:
    async with aiohttp.ClientSession() as session:
        print("### HTTP POST /v1/tts stream:true, pcm 24 kHz")
        rows = []
        for text in PHRASES:
            r = await http_stream(session, text, "pcm")
            rows.append(r)
            print(f"| {text[:28]} | {r} |")
            await asyncio.sleep(GAP_S)
        stats("HTTP first body byte", [r["first_byte_ms"] for r in rows if r.get("first_byte_ms")])

    print("\n### WS /v1/tts/live, pcm 24 kHz, one connection, one flush per leg")
    legs = await ws_legs(PHRASES)
    for text, r in zip(PHRASES, legs):
        print(f"| {text[:28]} | {r} |")
    stats("WS flush -> first audio", [r["first_audio_ms"] for r in legs if r.get("first_audio_ms")])


if __name__ == "__main__":
    asyncio.run(main())

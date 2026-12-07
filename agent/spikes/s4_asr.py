"""Spike S4 — Typhoon streaming-115M: finalize latency and CER.

    uv run python -m spikes.s4_asr --latency-ms 480
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import statistics
from pathlib import Path

import numpy as np
import websockets
from livekit import rtc

from spikes.common import FIXTURES, cer, now_ms, read_wav
from spikes.phrases import PHRASES

URL = "ws://localhost:8000/v1/realtime"
FRAME_MS = 20


def to_16k_frames(pcm: bytes, rate: int) -> list[bytes]:
    samples = np.frombuffer(pcm, dtype=np.int16)
    rs = rtc.AudioResampler(input_rate=rate, output_rate=16000, num_channels=1)
    step = rate * FRAME_MS // 1000
    out = bytearray()
    for i in range(0, len(samples), step):
        chunk = samples[i : i + step]
        if len(chunk) < step:
            chunk = np.pad(chunk, (0, step - len(chunk)))
        frame = rtc.AudioFrame(chunk.tobytes(), rate, 1, step)
        for f in rs.push(frame):
            out += bytes(f.data.cast("b"))
    for f in rs.flush():
        out += bytes(f.data.cast("b"))
    n = 16000 * FRAME_MS // 1000 * 2
    return [bytes(out[i : i + n]) for i in range(0, len(out), n)]


async def transcribe(path: Path, latency_ms: int) -> dict:
    pcm, rate = read_wav(path)
    frames = to_16k_frames(pcm, rate)
    async with websockets.connect(URL, subprotocols=["realtime"], max_size=None, ping_interval=None) as ws:
        ev = json.loads(await ws.recv())
        assert ev["type"] == "session.created", ev
        await ws.send(json.dumps({
            "type": "session.update",
            "session": {"type": "transcription",
                        "audio": {"input": {"format": {"type": "audio/pcm", "rate": 16000}}},
                        "typhoon": {"latency_ms": latency_ms}},
        }))
        t_start = now_ms()
        first_delta = None
        errors: list[str] = []

        async def reader(done: asyncio.Future):
            nonlocal first_delta
            async for raw in ws:
                e = json.loads(raw)
                t = e.get("type")
                if t == "conversation.item.input_audio_transcription.delta" and first_delta is None:
                    first_delta = now_ms() - t_start
                elif t == "error":
                    errors.append(e["error"].get("code", "?"))
                elif t == "conversation.item.input_audio_transcription.completed":
                    done.set_result((now_ms(), e.get("transcript", "")))
                    return

        done = asyncio.get_running_loop().create_future()
        rtask = asyncio.create_task(reader(done))
        for i, fr in enumerate(frames):
            await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(fr).decode()}))
            # real-time pacing
            delay = t_start + (i + 1) * FRAME_MS - now_ms()
            if delay > 0:
                await asyncio.sleep(delay / 1000)
        t_commit = now_ms()
        await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
        t_done, transcript = await asyncio.wait_for(done, timeout=15)
        rtask.cancel()
    return {
        "file": path.name,
        "audio_s": len(frames) * FRAME_MS / 1000,
        "first_delta_ms": first_delta,
        "finalize_ms": t_done - t_commit,
        "transcript": transcript,
        "errors": errors,
    }


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--latency-ms", type=int, default=480, choices=[80, 480, 1040])
    ap.add_argument("--dir", type=Path, default=FIXTURES)
    args = ap.parse_args()
    refs = dict(PHRASES)

    dirs = [args.dir] + ([args.dir / "human"] if (args.dir / "human").is_dir() else [])
    for d in dirs:
        files = sorted(d.glob("p*.wav"))
        if not files:
            continue
        await transcribe(files[0], args.latency_ms)  # warm-up, excluded
        rows = [await transcribe(f, args.latency_ms) for f in files]
        print(f"\n### {d.name} · latency_ms={args.latency_ms}")
        print("| file | audio s | first delta ms | finalize ms | CER | transcript | errors |\n|---|---|---|---|---|---|---|")
        cers = []
        for r in rows:
            ref = refs.get(r["file"][:-4], "")
            c = cer(ref, r["transcript"]) if ref else float("nan")
            cers.append(c)
            fd = f"{r['first_delta_ms']:.0f}" if r["first_delta_ms"] else "—"
            print(f"| {r['file']} | {r['audio_s']:.2f} | {fd} | {r['finalize_ms']:.0f} | {c:.2%} | {r['transcript']} | {','.join(r['errors']) or '—'} |")
        fin = [r["finalize_ms"] for r in rows]
        print(f"median finalize {statistics.median(fin):.0f} ms · max {max(fin):.0f} ms · median CER {statistics.median(cers):.2%}")


if __name__ == "__main__":
    asyncio.run(main())

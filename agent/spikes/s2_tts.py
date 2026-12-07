"""Spike S2 — Paxa TTS Flash v2 through TokenMe.

Measures TTFB/total per phrase, checks which Paxa options TokenMe passes
through (pcm, sample_rate, language), and writes Thai wav fixtures.

    uv run python -m spikes.s2_tts
"""

from __future__ import annotations

import asyncio
import io
import statistics

import av
import numpy as np

from nano.config import load_settings
from nano.providers.tokenme import TTS_MODEL, TTS_VOICE, make_tokenme_client
from spikes.common import FIXTURES, now_ms, write_wav
from spikes.phrases import PHRASES

# TokenMe 400s on "pcm": "response_format must be mp3, opus, or wav"
PRIMARY = "wav"


async def speak(client, text: str, *, response_format: str, extra_body: dict | None = None):
    """Returns (ttfb_ms, total_ms, content_type, body_bytes) or raises."""
    t0 = now_ms()
    ttfb = None
    chunks: list[bytes] = []
    async with client.audio.speech.with_streaming_response.create(
        model=TTS_MODEL,
        voice=TTS_VOICE,
        input=text,
        response_format=response_format,
        extra_body=extra_body,
    ) as resp:
        ctype = resp.headers.get("content-type", "")
        async for chunk in resp.iter_bytes():
            if ttfb is None and chunk:
                ttfb = now_ms() - t0
            chunks.append(chunk)
    return ttfb or 0.0, now_ms() - t0, ctype, b"".join(chunks)


def decode_to_pcm16_24k(data: bytes) -> bytes:
    container = av.open(io.BytesIO(data))
    resampler = av.AudioResampler(format="s16", layout="mono", rate=24000)
    out = bytearray()
    for frame in container.decode(audio=0):
        for f in resampler.resample(frame):
            out += f.to_ndarray().astype(np.int16).tobytes()
    for f in resampler.resample(None):
        out += f.to_ndarray().astype(np.int16).tobytes()
    return bytes(out)


async def main() -> None:
    client = make_tokenme_client(load_settings())
    rows = []
    # warm-up (connection setup), excluded
    await speak(client, "สวัสดีครับ", response_format=PRIMARY)

    for pid, text in PHRASES:
        ttfbs, totals, ctype, pcm24 = [], [], "", b""
        for _ in range(3):
            ttfb, total, ctype, body = await speak(client, text, response_format=PRIMARY)
            ttfbs.append(ttfb)
            totals.append(total)
            pcm24 = body
        pcm_ok = body[:4] == b"RIFF"  # wav = pcm16 + header; TokenMe rejects raw pcm

        try:
            _, _, _, pcm16k = await speak(
                client, text, response_format=PRIMARY, extra_body={"sample_rate": 16000}
            )
            ratio = len(pcm16k) / max(len(pcm24), 1)
            sr_pass = f"{'yes' if 0.62 <= ratio <= 0.71 else 'no'} ({ratio:.2f})"
        except Exception as e:  # noqa: BLE001
            sr_pass = f"error: {type(e).__name__}"

        try:
            await speak(client, text, response_format=PRIMARY, extra_body={"language": "th"})
            lang_ok = "yes"
        except Exception as e:  # noqa: BLE001
            lang_ok = f"error: {type(e).__name__}"

        fixture = FIXTURES / f"{pid}.wav"
        try:
            _, _, wctype, wav_body = await speak(client, text, response_format="wav")
            fixture.parent.mkdir(parents=True, exist_ok=True)
            if wav_body[:4] == b"RIFF":
                # normalise to 24 kHz mono pcm16 regardless of what came back
                write_wav(fixture, decode_to_pcm16_24k(wav_body), 24000)
                fix_note = "wav"
            else:
                write_wav(fixture, decode_to_pcm16_24k(wav_body), 24000)
                fix_note = f"decoded ({wctype})"
        except Exception as e:  # noqa: BLE001
            _, _, _, mp3 = await speak(client, text, response_format="mp3")
            write_wav(fixture, decode_to_pcm16_24k(mp3), 24000)
            fix_note = f"mp3 fallback ({type(e).__name__})"

        rows.append(
            (pid, statistics.median(ttfbs), statistics.median(totals), ctype, pcm_ok, sr_pass, lang_ok, fix_note)
        )

    print("| phrase | median TTFB ms | median total ms | content-type | wav ok | sample_rate passthrough | language ok | fixture |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r[0]} | {r[1]:.0f} | {r[2]:.0f} | {r[3]} | {r[4]} | {r[5]} | {r[6]} | {r[7]} |")
    all_ttfb = [r[1] for r in rows]
    print(f"\nOverall median TTFB: {statistics.median(all_ttfb):.0f} ms; fixtures in {FIXTURES}")


if __name__ == "__main__":
    asyncio.run(main())

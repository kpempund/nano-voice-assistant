"""S8: PoopeyASR against Typhoon through the running ASR service.

    uv run python -m spikes.s8_poopeyasr ws://127.0.0.1:8010/v1/realtime

Each phrase fixture is sent clean, quiet (a tenth of the level) and with white noise at 10 dB SNR.
CER ignores spaces and letter case. The phrases are TTS speech, not a person at a microphone.
"""

from __future__ import annotations

import asyncio
import base64
import json
import statistics
import sys

import numpy as np
from livekit import rtc
from websockets.asyncio.client import connect

from nano.stt.asr import _Mono16k
from spikes.common import FIXTURES, cer, now_ms, read_wav
from spikes.phrases import PHRASES

MODELS = ("typhoon", "poopeyasr")
RATE = 16_000


def load(name: str) -> np.ndarray:
    """The fixture at 16 kHz, resampled the way the agent resamples the microphone."""
    pcm, rate = read_wav(FIXTURES / f"{name}.wav")
    resampler = _Mono16k(rate, RATE)
    frame = rtc.AudioFrame(pcm, rate, 1, len(pcm) // 2)
    pcm = b"".join(bytes(f.data) for f in [*resampler.push(frame), *resampler.flush()])
    return np.frombuffer(pcm, dtype="<i2").astype(np.float64)


def variants(samples: np.ndarray) -> dict[str, np.ndarray]:
    noise = np.random.default_rng(8).standard_normal(len(samples))
    noise *= np.sqrt(np.mean(samples**2) / 10)  # 10 dB under the speech
    return {"clean": samples, "quiet": samples * 0.1, "noise": samples + noise}


async def transcribe(url: str, model: str, samples: np.ndarray, boost: list[str] = []) -> tuple[str, float]:
    pcm = np.clip(samples, -32768, 32767).astype("<i2").tobytes()
    async with connect(url, subprotocols=["realtime"], max_size=None) as ws:
        await ws.recv()  # session.created
        await ws.send(json.dumps({"type": "session.update", "session": {"audio": {"input": {
            "transcription": {"model": model, "boost": boost}}}}}))
        await ws.recv()  # session.updated
        for i in range(0, len(pcm), 6400):  # 200 ms, as the agent sends it
            await ws.send(json.dumps({"type": "input_audio_buffer.append",
                                      "audio": base64.b64encode(pcm[i:i + 6400]).decode()}))
        start = now_ms()
        await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
        while True:
            event = json.loads(await ws.recv())
            if event["type"] == "error":
                raise RuntimeError(event["error"])
            if event["type"].endswith("transcription.completed"):
                return event["transcript"], now_ms() - start


async def main(url: str) -> None:
    errors: dict[tuple[str, str], list[float]] = {}
    times: dict[str, list[float]] = {m: [] for m in MODELS}
    for name, text in PHRASES:
        for variant, samples in variants(load(name)).items():
            for model in MODELS:
                out, ms = await transcribe(url, model, samples)
                score = cer(text.lower(), out.lower())
                errors.setdefault((model, variant), []).append(score)
                times[model].append(ms)
                print(f"{name} {variant:5} {model:9} {ms:5.0f} ms  CER {score:5.1%}  {out}")
    for model in MODELS:
        row = "  ".join(f"{v} {statistics.mean(errors[model, v]):.1%}" for v in ("clean", "quiet", "noise"))
        print(f"\n{model}: mean CER {row}; median {statistics.median(times[model]):.0f} ms")

    gap = np.zeros(RATE)
    long = np.concatenate([part for name, _ in PHRASES * 2 for part in (load(name), gap)])
    text = "".join(t for _, t in PHRASES * 2)
    print(f"\nlong clip, {len(long) / RATE:.0f} s:")
    for model in MODELS:
        out, ms = await transcribe(url, model, long)
        print(f"  {model:9} {ms:5.0f} ms  CER {cer(text.lower(), out.lower()):5.1%}  ...{out[-60:]}")

    print("\nboost words on PoopeyASR:")
    for name, words in (("p4", ["พี่บอส"]), ("p4", ["พี่บอย"]), ("p6", ["google calendar"])):
        out, _ = await transcribe(url, "poopeyasr", load(name), words)
        print(f"  {name} {words}: {out}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1]))

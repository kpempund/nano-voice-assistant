"""Local Thai TTS: Wayu-Paxa-TTS-Edge behind `POST /v1/tts`.

The reply is mono PCM16 at 24 kHz for one piece of text; the agent sends one clause at a time.
The model loads and warms up before the port opens, so a server that answers can speak.

The weights are CC-BY-NC-4.0: non-commercial use only.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Callable
from typing import Any

import numpy as np
from fastapi import FastAPI, Response
from pydantic import BaseModel, Field, field_validator

MODEL_REPO = "wayu-ai/wayu-paxa-tts-edge"
MODEL_REVISION = "8196688df56a8d08ccfa186505343adff412ab6b"
SAMPLE_RATE = 24_000
MAX_TEXT = 1000
_SILENCE_SAMPLES = SAMPLE_RATE // 10
# Keep in step with WAYU_VOICES in api/nano_api/voices.py
VOICES = (
    "f_elderly_low", "f_elderly_soft", "f_mid_clear", "f_mid_warm", "f_teen_bright", "f_young_bright",
    "f_young_clear", "f_young_warm", "m_elderly_deep", "m_mid_warm", "m_teen_bright", "m_young_clear",
)

log = logging.getLogger("wayu-tts")

# (text, voice or None for WAYU_VOICE) -> mono float32 at SAMPLE_RATE
Synthesize = Callable[[str, str | None], np.ndarray]


class SpeechRequest(BaseModel):
    text: str = Field(max_length=MAX_TEXT)
    voice: str | None = None

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be empty")
        return value.strip()

    @field_validator("voice")
    @classmethod
    def known_voice(cls, value: str | None) -> str | None:
        if value is not None and value not in VOICES:
            raise ValueError(f"unknown voice {value!r}")
        return value


def create_app(synthesize: Synthesize) -> FastAPI:
    app = FastAPI(title="Wayu TTS")
    model_lock = asyncio.Lock()  # one synthesis on the GPU at a time

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "service": "wayu-tts"}

    @app.post("/v1/tts")
    async def speak(body: SpeechRequest) -> Response:
        started = time.perf_counter()
        async with model_lock:
            audio = await asyncio.to_thread(synthesize, body.text, body.voice)
        if not len(audio):  # nothing speakable, such as a lone emoji
            audio = np.zeros(_SILENCE_SAMPLES, dtype=np.float32)
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        log.info(
            "spoke %d chars in %.0f ms", len(body.text), (time.perf_counter() - started) * 1000
        )
        return Response(pcm, media_type="audio/pcm", headers={"x-sample-rate": str(SAMPLE_RATE)})

    return app


def model_folder(download: Callable[..., str]) -> str:
    """The files on disk, without asking the internet for them on each start."""
    try:
        return download(MODEL_REPO, revision=MODEL_REVISION, local_files_only=True)
    except FileNotFoundError:
        return download(MODEL_REPO, revision=MODEL_REVISION)


def load_model() -> Synthesize:
    import torch
    import wayu_tts.tts as wayu
    from huggingface_hub import snapshot_download

    if not torch.cuda.is_available():  # the CPU would take about a second for each sentence
        raise SystemExit("Wayu needs an NVIDIA GPU with a current driver")
    voice = os.environ.get("WAYU_VOICE", "f_young_warm")
    speed = float(os.environ.get("WAYU_SPEED", "1.0"))
    seed = int(os.environ.get("WAYU_SEED", "0"))
    wayu.JOIN_SILENCE_SECONDS = float(os.environ.get("WAYU_PAUSE", "0"))
    model = wayu.ThaiTTS.from_pretrained(model_folder(snapshot_download), device="cuda")
    model.load_voice(voice)  # a wrong voice name fails here, not on the first reply

    def synthesize(text: str, asked: str | None) -> np.ndarray:
        return model(text, voice=asked or voice, speed=speed, seed=seed)  # the model keeps each voice read

    return synthesize


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    started = time.monotonic()
    synthesize = load_model()
    synthesize("สวัสดีครับ hello", None)  # the first call, and the English frontend, are much slower
    print(f"wayu-tts preload: model ready in {time.monotonic() - started:.1f}s", flush=True)
    uvicorn.run(create_app(synthesize), host=os.environ.get("WAYU_HOST") or "127.0.0.1",
                port=int(os.environ.get("WAYU_PORT") or 8002))

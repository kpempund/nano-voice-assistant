"""Thai speech recognition for push-to-talk: `typhoon-asr-realtime` over a WebSocket.

A client appends PCM16 audio while the button is held and sends `commit` on release; the whole
utterance is then transcribed in one pass. The events are a subset of the OpenAI Realtime
transcription API, without interim deltas.

The model loads before the port opens, so a server that accepts connections can transcribe.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections.abc import Callable
from typing import Any

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

MODEL_REPO = "typhoon-ai/typhoon-asr-realtime"
MODEL_REVISION = "2c58a30ba9a3bf92d095a5df91bec6996f04c3a1"
MODEL_FILE = "typhoon-asr-realtime.nemo"
SAMPLE_RATE = 16_000
MIN_SAMPLES = SAMPLE_RATE // 10  # shorter than this holds no speech
_COMPLETED = "conversation.item.input_audio_transcription.completed"

log = logging.getLogger("asr")

Transcribe = Callable[[np.ndarray], str]  # mono float32 at SAMPLE_RATE -> text


class BadEvent(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def create_app(transcribe: Transcribe) -> FastAPI:
    app = FastAPI(title="Typhoon ASR")
    model_lock = asyncio.Lock()  # one utterance on the GPU at a time

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "service": "typhoon-asr-realtime"}

    @app.websocket("/v1/realtime")
    async def realtime(ws: WebSocket) -> None:
        await ws.accept(subprotocol="realtime" if "realtime" in ws.scope["subprotocols"] else None)
        audio = bytearray()

        async def send(event: dict[str, Any]) -> None:
            await ws.send_text(json.dumps(event, ensure_ascii=False))

        try:
            await send({"type": "session.created", "session": {"model": "typhoon-asr-realtime"}})
            while True:
                raw = await ws.receive_text()
                try:
                    event = json.loads(raw)
                    kind = event.get("type")
                    if kind == "session.update":
                        _check_format(event)
                        await send({"type": "session.updated", "session": event.get("session")})
                    elif kind == "input_audio_buffer.append":
                        audio += _pcm16(event.get("audio"))
                    elif kind == "input_audio_buffer.commit":
                        await send({"type": "input_audio_buffer.committed"})
                        samples = np.frombuffer(bytes(audio), dtype="<i2").astype(np.float32) / 32768
                        audio.clear()
                        text = ""
                        if len(samples) >= MIN_SAMPLES:
                            started = time.perf_counter()
                            async with model_lock:
                                text = await asyncio.to_thread(transcribe, samples)
                            log.info(
                                "transcribed %.1fs of audio in %.0f ms",
                                len(samples) / SAMPLE_RATE,
                                (time.perf_counter() - started) * 1000,
                            )
                        await send({"type": _COMPLETED, "transcript": text})
                    else:
                        raise BadEvent("unsupported_event", f"unsupported event type {kind!r}")
                except WebSocketDisconnect:
                    raise
                except BadEvent as e:
                    await send(_error(e.code, str(e)))
                except Exception as e:  # report it and keep the connection
                    log.exception("request failed")
                    await send(_error("server_error", str(e)))
        except WebSocketDisconnect:
            pass

    return app


def _check_format(event: dict[str, Any]) -> None:
    fmt = event.get("session", {}).get("audio", {}).get("input", {}).get("format", {})
    if fmt.get("type", "audio/pcm") != "audio/pcm" or fmt.get("rate", SAMPLE_RATE) != SAMPLE_RATE:
        raise BadEvent("unsupported_audio_format", f"only audio/pcm at {SAMPLE_RATE} Hz is supported")


def _pcm16(encoded: Any) -> bytes:
    try:
        data = base64.b64decode(encoded, validate=True)
    except (TypeError, ValueError) as e:
        raise BadEvent("invalid_audio", "audio must be base64 PCM16") from e
    if len(data) % 2:
        raise BadEvent("invalid_audio", "PCM16 audio must have an even number of bytes")
    return data


def _error(code: str, message: str) -> dict[str, Any]:
    return {"type": "error", "error": {"code": code, "message": message}}


def load_model() -> Transcribe:
    import nemo.collections.asr as nemo_asr
    from huggingface_hub import hf_hub_download
    from nemo.utils import logging as nemo_logging

    nemo_logging.setLevel(logging.ERROR)  # otherwise every utterance logs warnings
    path = hf_hub_download(MODEL_REPO, MODEL_FILE, revision=MODEL_REVISION)
    model = nemo_asr.models.ASRModel.restore_from(path, map_location="cuda").eval()

    def transcribe(samples: np.ndarray) -> str:
        out = model.transcribe([samples], batch_size=1, verbose=False)
        first = (out[0] if isinstance(out, tuple) else out)[0]
        return getattr(first, "text", first)

    return transcribe


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    started = time.monotonic()
    transcribe = load_model()
    transcribe(np.zeros(SAMPLE_RATE * 2, dtype=np.float32))  # the first call is much slower
    print(f"asr preload: model ready in {time.monotonic() - started:.1f}s", flush=True)
    uvicorn.run(create_app(transcribe), host="0.0.0.0", port=8000)

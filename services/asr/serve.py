"""Thai speech recognition for push-to-talk over a WebSocket: Typhoon or Paxa PoopeyASR.

A client appends PCM16 audio while the button is held and sends `commit` on release; the whole
utterance is then transcribed in one pass. The events are a subset of the OpenAI Realtime
transcription API, without interim deltas. `session.update` names the model, and the words to
listen for, in `session.audio.input.transcription`; without it the model is Typhoon.

The models load before the port opens, so a server that accepts connections can transcribe.
They run on the CPU, which is fast enough for push-to-talk and leaves the GPU memory free.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

MODEL_REPO = "typhoon-ai/typhoon-asr-realtime"
MODEL_REVISION = "2c58a30ba9a3bf92d095a5df91bec6996f04c3a1"
MODEL_FILE = "typhoon-asr-realtime.nemo"
POOPEY_REPO = "paxalabs/paxa-poopeyasr-50m"  # gated: accept the terms once (see README)
POOPEY_REVISION = "8663a4bceb31ca0c7993a786dd1ea7fbb418c220"
POOPEY_FILES = ["config.json", "model.safetensors"]
DEFAULT_MODEL = "typhoon"
KNOWN_MODELS = (DEFAULT_MODEL, "poopeyasr")
SAMPLE_RATE = 16_000
MIN_SAMPLES = SAMPLE_RATE // 10  # shorter than this holds no speech
_COMPLETED = "conversation.item.input_audio_transcription.completed"

log = logging.getLogger("asr")

# mono float32 at SAMPLE_RATE, words to listen for -> text
Transcribe = Callable[[np.ndarray, list[str]], str]


class BadEvent(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def create_app(models: Mapping[str, Transcribe]) -> FastAPI:
    app = FastAPI(title="Nano ASR")
    model_lock = asyncio.Lock()  # one utterance at a time

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "service": "asr", "models": list(models)}

    @app.websocket("/v1/realtime")
    async def realtime(ws: WebSocket) -> None:
        await ws.accept(subprotocol="realtime" if "realtime" in ws.scope["subprotocols"] else None)
        audio = bytearray()
        model, boost = DEFAULT_MODEL, []

        async def send(event: dict[str, Any]) -> None:
            await ws.send_text(json.dumps(event, ensure_ascii=False))

        try:
            await send({"type": "session.created", "session": {"models": list(models)}})
            while True:
                raw = await ws.receive_text()
                try:
                    event = json.loads(raw)
                    kind = event.get("type")
                    if kind == "session.update":
                        _check_format(event)
                        model, boost = _transcription(event, model, boost)
                        _check_loaded(model, models)  # kept: a commit must not use another one
                        await send({"type": "session.updated", "session": event.get("session")})
                    elif kind == "input_audio_buffer.append":
                        audio += _pcm16(event.get("audio"))
                    elif kind == "input_audio_buffer.commit":
                        await send({"type": "input_audio_buffer.committed"})
                        samples = np.frombuffer(bytes(audio), dtype="<i2").astype(np.float32) / 32768
                        audio.clear()
                        text = ""
                        _check_loaded(model, models)
                        if len(samples) >= MIN_SAMPLES:
                            started = time.perf_counter()
                            async with model_lock:
                                text = await asyncio.to_thread(models[model], samples, boost)
                            log.info(
                                "%s transcribed %.1fs of audio in %.0f ms",
                                model,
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


def _transcription(event: dict[str, Any], model: str, boost: list[str]) -> tuple[str, list[str]]:
    """The model and boost words a `session.update` asks for; what it leaves out stays."""
    chosen = event.get("session", {}).get("audio", {}).get("input", {}).get("transcription", {})
    model = chosen.get("model", model)
    boost = chosen.get("boost", boost)
    if model not in KNOWN_MODELS:
        raise BadEvent("unknown_model", f"unknown model {model!r}")
    if not isinstance(boost, list) or not all(isinstance(word, str) for word in boost):
        raise BadEvent("invalid_boost", "boost must be a list of words")
    return model, boost


def _check_loaded(model: str, models: Mapping[str, Transcribe]) -> None:
    if model not in models:
        raise BadEvent("model_unavailable", f"{model} is not loaded; see the asr service log")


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


def load_typhoon() -> Transcribe:
    import nemo.collections.asr as nemo_asr
    from huggingface_hub import hf_hub_download
    from nemo.utils import logging as nemo_logging

    nemo_logging.setLevel(logging.ERROR)  # otherwise every utterance logs warnings
    path = hf_hub_download(MODEL_REPO, MODEL_FILE, revision=MODEL_REVISION)
    model = nemo_asr.models.ASRModel.restore_from(path, map_location="cpu").eval()

    def transcribe(samples: np.ndarray, boost: list[str]) -> str:  # Typhoon takes no boost words
        out = model.transcribe([samples], batch_size=1, verbose=False)
        first = (out[0] if isinstance(out, tuple) else out)[0]
        return getattr(first, "text", first)

    return transcribe


def load_poopeyasr() -> Transcribe:
    import poopeyasr
    from huggingface_hub import snapshot_download

    where = {"repo_id": POOPEY_REPO, "revision": POOPEY_REVISION, "allow_patterns": POOPEY_FILES}
    try:  # no token is needed once the weights are in the volume
        path = snapshot_download(**where, local_files_only=True)
        model = poopeyasr.load(path, device="cpu")
    except Exception:
        model = poopeyasr.load(snapshot_download(**where), device="cpu")

    def transcribe(samples: np.ndarray, boost: list[str]) -> str:
        return model.transcribe(samples, boost=boost or None)["text"]

    return transcribe


def load_models() -> dict[str, Transcribe]:
    """Typhoon must load; PoopeyASR is left out when it cannot, and the service still works."""
    silence = np.zeros(SAMPLE_RATE * 2, dtype=np.float32)  # the first call is much slower
    models = {DEFAULT_MODEL: load_typhoon()}
    models[DEFAULT_MODEL](silence, [])
    try:
        poopey = load_poopeyasr()
        poopey(silence, [])
        models["poopeyasr"] = poopey
    except Exception:
        log.exception("PoopeyASR did not load; only Typhoon is served")
    return models


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    started = time.monotonic()
    models = load_models()
    print(f"asr preload: {', '.join(models)} ready in {time.monotonic() - started:.1f}s", flush=True)
    uvicorn.run(create_app(models), host="0.0.0.0", port=8000)

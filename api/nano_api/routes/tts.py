"""A sample of one voice for the Settings page: one fixed sentence, never the caller's text."""

from __future__ import annotations

import io
import wave
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, model_validator

from nano_api.config import ApiSettings
from nano_api.voices import PAXA_VOICES, WAYU_VOICES

router = APIRouter()

PAXA_URL = "https://api.paxalabs.com/v1/tts"
PAXA_MODEL = "paxa-tts-flash-v2"
_VOICES = {"paxa": PAXA_VOICES, "wayu": WAYU_VOICES}
_UNREACHABLE = {
    "paxa": "Cannot reach Paxa",
    "wayu": "Wayu is not ready. The Nano app starts it when you choose it, which takes about half "
    "a minute. With Docker, start it first (see README).",
}


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    engine: Literal["paxa", "wayu"]
    voice: str

    @model_validator(mode="after")
    def known_voice(self) -> PreviewRequest:
        if self.voice not in _VOICES[self.engine]:
            raise ValueError(f"unknown {self.engine} voice")
        return self


def _sentence(gender: str) -> str:
    particle = "ค่ะ" if gender == "f" else "ครับ"
    return f"สวัสดี{particle} นี่คือเสียงของนาโน{particle}"


def _wav(pcm: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:  # Wayu sends mono PCM16 at 24 kHz
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm)
    return out.getvalue()


@router.post("/tts/preview")
async def preview(body: PreviewRequest, request: Request) -> Response:
    settings: ApiSettings = request.app.state.settings
    payload = {"text": _sentence(_VOICES[body.engine][body.voice]), "voice": body.voice}
    headers = {}
    if body.engine == "paxa":
        if not settings.paxa_api_key:
            raise HTTPException(503, "PAXA_API_KEY is not set")
        url = PAXA_URL
        payload |= {"model": PAXA_MODEL, "format": "wav"}
        headers["Authorization"] = f"Bearer {settings.paxa_api_key}"
    else:
        url = f"{settings.wayu_url.rstrip('/')}/v1/tts"

    name = body.engine.title()
    try:
        async with httpx.AsyncClient(transport=request.app.state.preview_transport, timeout=20) as client:
            reply = await client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(502, _UNREACHABLE[body.engine]) from exc
    if reply.status_code != 200:
        try:
            reason = str(reply.json()["title"])
        except (ValueError, KeyError, TypeError):
            reason = f"HTTP {reply.status_code}"
        raise HTTPException(502, f"{name} refused the sample: {reason}")

    audio = reply.content if body.engine == "paxa" else _wav(reply.content)
    return Response(audio, media_type="audio/wav")

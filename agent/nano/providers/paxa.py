"""Paxa direct TTS stage (design D8, revised after S2b): streaming over WS /v1/tts/live."""

from __future__ import annotations

from collections.abc import Callable

from nano.config import Settings
from nano.tts.paxa_direct import VOICE, PaxaTTS


def make_tts(
    settings: Settings, *, voice: str = VOICE, on_first_audio: Callable[[int], None] | None = None
) -> PaxaTTS:
    return PaxaTTS(api_key=settings.paxa_api_key, voice=voice, on_first_audio=on_first_audio)

"""Paxa direct TTS stage (design D8, revised after S2b): streaming over WS /v1/tts/live."""

from __future__ import annotations

from nano.config import Settings
from nano.tts.paxa_direct import PaxaTTS


def make_tts(settings: Settings) -> PaxaTTS:
    return PaxaTTS(api_key=settings.paxa_api_key)

"""The session's voice engine, chosen on the Settings page and replaceable between conversations."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from livekit.agents import tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

from nano.api_client import UserSettings
from nano.config import Settings
from nano.providers.paxa import make_tts
from nano.tts.thai_tokenizer import ThaiSentenceTokenizer
from nano.tts.wayu import WayuTTS


def build_tts(
    settings: Settings,
    user: UserSettings,
    *,
    on_first_audio: Callable[[int], None] | None = None,
) -> tts.TTS:
    if user.tts_provider == "wayu":
        return tts.StreamAdapter(
            tts=WayuTTS(url=settings.wayu_url, voice=user.wayu_voice, on_first_audio=on_first_audio),
            sentence_tokenizer=ThaiSentenceTokenizer(),
        )
    return make_tts(settings, voice=user.paxa_voice, on_first_audio=on_first_audio)


def _choice(user: UserSettings) -> tuple[str, str]:
    """The engine and its voice; the other engine's voice changes nothing."""
    return user.tts_provider, user.wayu_voice if user.tts_provider == "wayu" else user.paxa_voice


class SwitchableTTS(tts.TTS):
    """Delegates to the current TTS. AgentSession keeps this one object for its whole life.

    Every choice must stream and give 24 kHz mono: the session reads that once, at the start.
    """

    def __init__(self, build: Callable[[UserSettings], tts.TTS], user: UserSettings) -> None:
        current = build(user)
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=True),
            sample_rate=current.sample_rate,
            num_channels=current.num_channels,
        )
        self._build = build
        self._closing: set[asyncio.Task] = set()
        self._use(current, user)

    def _use(self, current: tts.TTS, user: UserSettings) -> None:
        self._current, self._choice = current, _choice(user)
        current.on("metrics_collected", self._forward_metrics)
        current.on("error", self._forward_error)

    def _forward_metrics(self, *args) -> None:
        self.emit("metrics_collected", *args)

    def _forward_error(self, *args) -> None:
        self.emit("error", *args)

    def switch(self, user: UserSettings) -> None:
        """Start a new conversation on the chosen TTS; the old one closes in the background."""
        if _choice(user) == self._choice:
            return
        old = self._current
        self._use(self._build(user), user)
        self._current.prewarm()
        task = asyncio.create_task(old.aclose())
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    @property
    def model(self) -> str:
        return self._current.model

    @property
    def provider(self) -> str:
        return self._current.provider

    def synthesize(self, text: str, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        return self._current.synthesize(text, conn_options=conn_options)

    def stream(self, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        return self._current.stream(conn_options=conn_options)

    def prewarm(self) -> None:
        self._current.prewarm()

    async def aclose(self) -> None:
        await self._current.aclose()
        await asyncio.gather(*self._closing, return_exceptions=True)

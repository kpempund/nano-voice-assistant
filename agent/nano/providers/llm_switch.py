"""The session's LLM, chosen on the Settings page and replaceable between conversations."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from livekit.agents import llm
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

from nano.api_client import UserSettings
from nano.config import Settings
from nano.pc.quick import MailTaint
from nano.providers.claude_code import ClaudeCodeLLM
from nano.providers.openai_llm import make_llm
from nano.speech_style import polite


def build_llm(
    settings: Settings, user: UserSettings, *, instructions: str, tools: list,
    taint: MailTaint | None = None,
) -> llm.LLM:
    if user.llm_provider == "claude_code":
        return ClaudeCodeLLM(
            model=user.model, effort=user.effort, instructions=instructions, tools=tools,
            taint=taint, polite=lambda text: polite(text, user.particle),
        )
    return make_llm(settings, model=user.model, effort=user.effort)


class SwitchableLLM(llm.LLM):
    """Delegates to the current LLM. AgentSession keeps this one object for its whole life."""

    def __init__(self, build: Callable[[UserSettings], llm.LLM], user: UserSettings) -> None:
        super().__init__()
        self._build = build
        self._closing: set[asyncio.Task] = set()
        self._use(user)

    def _use(self, user: UserSettings) -> None:
        self._current = self._build(user)
        self._current.on("metrics_collected", self._forward_metrics)
        self._current.on("error", self._forward_error)

    def _forward_metrics(self, *args) -> None:
        self.emit("metrics_collected", *args)

    def _forward_error(self, *args) -> None:
        self.emit("error", *args)

    def switch(self, user: UserSettings) -> None:
        """Start a new conversation on the chosen LLM; the old one closes in the background."""
        old = self._current
        self._use(user)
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

    def chat(self, *, chat_ctx, tools=None, conn_options=DEFAULT_API_CONNECT_OPTIONS, **kwargs):
        return self._current.chat(
            chat_ctx=chat_ctx, tools=tools, conn_options=conn_options, **kwargs
        )

    def prewarm(self, *, loop=None) -> None:
        self._current.prewarm(loop=loop)

    async def aclose(self) -> None:
        await self._current.aclose()
        await asyncio.gather(*self._closing, return_exceptions=True)
        await super().aclose()

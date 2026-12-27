"""UI event emitter: versioned JSON payloads on the `nano.events` text stream."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Literal

from nano.gate import PendingAction

if TYPE_CHECKING:
    from livekit import rtc

log = logging.getLogger(__name__)

TOPIC = "nano.events"
EventSink = Callable[[str], Awaitable[None]]


def room_sink(room: rtc.Room) -> EventSink:
    async def send(text: str) -> None:
        await room.local_participant.send_text(text, topic=TOPIC)

    return send


class UiEvents:
    def __init__(self, sink: EventSink, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._sink = sink
        self._clock = clock
        self.last_health: dict[str, dict] = {}
        self.last_pc_task: dict | None = None

    async def emit(self, type: str, **payload) -> None:
        try:
            text = json.dumps({"v": 1, "type": type, **payload}, ensure_ascii=False)
            await self._sink(text)
        except Exception:
            log.warning("failed to emit UI event %r", type, exc_info=True)

    async def tool_call(self, name: str, status: Literal["running", "done", "error"]) -> None:
        await self.emit("tool_call", name=name, status=status)

    async def card(self, card: Literal["events", "emails"], items: list[dict]) -> None:
        await self.emit("card", card=card, items=items)

    async def confirm(self, action: PendingAction) -> None:
        await self.emit("confirm", action={
            "id": action.id,
            "tool": action.tool,
            "summary": action.summary_th,
            "details": action.details,
            "expires_in_s": max(0, round(action.expires_at - self._clock())),
        })

    async def confirm_update(self, action: PendingAction) -> None:
        await self.emit("confirm_update", id=action.id, state=str(action.state))

    async def latency(self, *, asr_ms: int | None, llm_ttft_ms: int | None,
                      tts_first_ms: int | None, total_ms: int | None) -> None:
        await self.emit("latency", asr_ms=asr_ms, llm_ttft_ms=llm_ttft_ms,
                        tts_first_ms=tts_first_ms, total_ms=total_ms)

    async def health(self, component: Literal["asr", "google", "llm", "tts", "pc"], ok: bool,
                     detail: str = "") -> None:
        self.last_health[component] = {"component": component, "ok": ok, "detail": detail}
        await self.emit("health", component=component, ok=ok, detail=detail)

    async def resend_health(self) -> None:
        """Re-emit the latest health per component and a running PC task (for a UI that joined after start-up)."""
        for payload in list(self.last_health.values()):
            await self.emit("health", **payload)
        if self.last_pc_task and self.last_pc_task["state"] in ("running", "waiting"):
            await self.emit("pc_task", **self.last_pc_task)

    async def pc_task(self, *, id: str, app: str, goal: str, state: str, step: str, steps_done: int) -> None:
        self.last_pc_task = {"id": id, "app": app, "goal": goal, "state": state, "step": step,
                             "steps_done": steps_done}
        await self.emit("pc_task", **self.last_pc_task)

    async def error(self, code: str, message: str) -> None:
        await self.emit("error", code=code, message=message)

"""Questions from a running PC task: shown and spoken like every approval, and answered only by you."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from nano.gate import Gate, PendingAction, State
from nano.mcp.eliciting import ElicitDecision, ElicitRequest
from nano.ui_events import UiEvents

SERVER = "pc_task"
QUESTION = "{message} ให้ทำไหมครับ"
ALLOWED = "อนุญาตแล้ว งานกำลังทำต่อ"
MAX_WAIT_S = 60.0  # for another approval to end
POLL_S = 0.1


class Asker:
    def __init__(self, gate: Gate, events: UiEvents, *, speak: Callable[..., None],
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self.waiting = False
        self.on_waiting: Callable[[bool], Awaitable[None]] | None = None
        self._gate = gate
        self._events = events
        self._speak = speak
        self._clock = clock
        self._sleep = sleep
        self._cancelled = False
        self._action: PendingAction | None = None
        self._decided = asyncio.Event()
        gate.on_change(self._on_change)

    def _on_change(self, action: PendingAction) -> None:
        if action is self._action and action.state not in (State.PENDING, State.EXECUTING):
            self._decided.set()

    async def __call__(self, request: ElicitRequest) -> ElicitDecision:
        self.waiting, self._cancelled = True, False
        try:
            await self._tell(True)
            return ElicitDecision("accept", {"ok": True}) if await self._ask(request.message) else ElicitDecision("decline")
        finally:
            self.cancel()  # when the call was dropped the card must go too
            self.waiting, self._action = False, None
            await self._tell(False)

    async def _tell(self, waiting: bool) -> None:
        if self.on_waiting is not None:
            await self.on_waiting(waiting)

    async def _ask(self, message: str) -> bool:
        until = self._clock() + MAX_WAIT_S
        while self._gate.current is not None:  # an open approval is never replaced by a step
            if self._cancelled or self._clock() >= until:
                return False
            await self._sleep(POLL_S)
        if self._cancelled:
            return False
        self._decided.clear()
        self._action = action = self._gate.propose(
            server=SERVER, tool="press", args={}, summary_th=message, details={}, heard=False)
        await self._events.confirm(action)
        self._speak(QUESTION.format(message=message), still=lambda: action.state == State.PENDING,
                    heard=lambda: self._gate.heard(action))
        await self._decided.wait()
        return action.state == State.DONE

    async def execute(self, action: PendingAction) -> str:
        """The gate's executor for these: the yes itself is the work, the program does the rest."""
        return ALLOWED

    def cancel(self) -> None:
        self._cancelled = True
        if self._action is not None and self._action.state == State.PENDING:
            self._gate.cancel(self._action.id, decided_by="stopped")

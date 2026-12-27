"""Confirmation gate: one pending write action at a time, executed only on confirm."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

log = logging.getLogger(__name__)

NOT_FOUND_TH = "ไม่พบรายการที่รอยืนยันครับ"
EXPIRED_TH = "รายการนี้หมดเวลายืนยันแล้วครับ"
ALREADY_TH = "รายการนี้ดำเนินการไปแล้วครับ"
CANCELLED_TH = "ยกเลิกแล้วครับ"
FAILED_TH = "ทำรายการไม่สำเร็จครับ"
SUCCESS_TH = "เรียบร้อยแล้วครับ"
NEEDS_USER_TH = "ต้องให้ผู้ใช้ยืนยันก่อนครับ"


class State(StrEnum):
    PENDING = "PENDING"
    EXECUTING = "EXECUTING"
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


Decider = Literal["voice", "ui", "timeout", "replaced", "new_session", "stopped"]


@dataclass
class PendingAction:
    id: str
    server: str
    tool: str
    args: dict
    summary_th: str
    details: dict
    created_at: float
    expires_at: float
    source: Literal["wrapper", "elicitation"] = "wrapper"
    state: State = State.PENDING
    decided_by: Decider | None = None
    result: str | None = None
    error: str | None = None
    user_turn: int = 0
    needs_hearing: bool = False  # it came by itself: a voice yes must have begun after it was heard
    heard: bool = True


class GateFailure(Exception):
    """An approved action failed, and the executor knows why: its text goes to the user instead of FAILED_TH."""


Executor = Callable[[PendingAction], Awaitable[str]]


@dataclass(frozen=True)
class GateOutcome:
    ok: bool
    message_th: str
    action: PendingAction | None


class Gate:
    TTL_S = 60.0

    def __init__(
        self,
        executor: Executor,
        *,
        clock: Callable[[], float] = time.monotonic,
        new_id: Callable[[], str] = lambda: uuid.uuid4().hex[:8],
    ) -> None:
        self._executor = executor
        self._clock = clock
        self._new_id = new_id
        self._lock = asyncio.Lock()
        self._actions: dict[str, PendingAction] = {}
        self._pending: PendingAction | None = None
        self._callbacks: list[Callable[[PendingAction], None]] = []
        self._user_turns = 0
        self._heard_before_turn: PendingAction | None = None

    def note_user_turn(self) -> None:
        """Call each time the user finishes a turn; a voice confirm needs one after the proposal."""
        self._user_turns += 1

    def note_turn_began(self) -> None:
        """Call when the user begins to speak: what they say can only answer what they have heard by now."""
        self._heard_before_turn = self._pending if self._pending and self._pending.heard else None

    def heard(self, action: PendingAction) -> None:
        action.heard = True

    def on_change(self, cb: Callable[[PendingAction], None]) -> None:
        self._callbacks.append(cb)

    def _notify(self, action: PendingAction) -> None:
        for cb in self._callbacks:
            try:
                cb(action)
            except Exception:
                log.exception("gate on_change callback failed")

    def _cancel(self, action: PendingAction, decided_by: Decider) -> None:
        action.state = State.CANCELLED
        action.decided_by = decided_by
        if self._pending is action:
            self._pending = None
        self._notify(action)

    def _is_expired(self, action: PendingAction) -> bool:
        return action.state == State.PENDING and self._clock() >= action.expires_at

    @property
    def current(self) -> PendingAction | None:
        p = self._pending
        if p is not None and self._is_expired(p):
            self._cancel(p, "timeout")
            return None
        return p

    def propose(self, *, server: str, tool: str, args: dict, summary_th: str, details: dict,
                heard: bool = True) -> PendingAction:
        """`heard` False: a question that comes by itself, see heard()."""
        old = self.current
        if old is not None:
            self._cancel(old, "replaced")
        now = self._clock()
        action = PendingAction(
            id=self._new_id(), server=server, tool=tool, args=args,
            summary_th=summary_th, details=details,
            created_at=now, expires_at=now + self.TTL_S, user_turn=self._user_turns, needs_hearing=not heard, heard=heard,
        )
        self._actions[action.id] = action
        self._pending = action
        self._notify(action)
        return action

    async def confirm(self, action_id: str, *, decided_by: Decider) -> GateOutcome:
        async with self._lock:
            action = self._actions.get(action_id)
            if action is None:
                return GateOutcome(False, NOT_FOUND_TH, None)
            if self._is_expired(action):
                self._cancel(action, "timeout")
                return GateOutcome(False, EXPIRED_TH, action)
            if action.state == State.CANCELLED:
                msg = EXPIRED_TH if action.decided_by == "timeout" else NOT_FOUND_TH
                return GateOutcome(False, msg, action)
            if action.state == State.FAILED:
                return GateOutcome(False, FAILED_TH, action)
            if action.state != State.PENDING:
                return GateOutcome(False, ALREADY_TH, action)
            unheard = action.needs_hearing and self._heard_before_turn is not action
            if decided_by == "voice" and (unheard or action.user_turn == self._user_turns):
                return GateOutcome(False, NEEDS_USER_TH, action)
            action.state = State.EXECUTING
            action.decided_by = decided_by
            if self._pending is action:
                self._pending = None
            self._notify(action)
        try:
            action.result = await self._executor(action)
        except BaseException as exc:
            interrupted = not isinstance(exc, Exception)  # e.g. CancelledError
            explained = isinstance(exc, GateFailure)
            if interrupted:
                action.error = "interrupted"
            elif explained:
                action.error = str(exc)
            else:
                log.exception("gate executor failed for %s", action.tool)
                action.error = f"{type(exc).__name__}: {exc}"
            action.state = State.FAILED
            self._notify(action)
            if interrupted:
                raise
            return GateOutcome(False, str(exc) if explained else FAILED_TH, action)
        action.state = State.DONE
        self._notify(action)
        return GateOutcome(True, SUCCESS_TH, action)

    def cancel(self, action_id: str, *, decided_by: Decider) -> GateOutcome:
        action = self._actions.get(action_id)
        if action is None:
            return GateOutcome(False, NOT_FOUND_TH, None)
        if self._is_expired(action):
            self._cancel(action, "timeout")
            return GateOutcome(False, EXPIRED_TH, action)
        if action.state in (State.EXECUTING, State.DONE, State.FAILED):
            return GateOutcome(False, ALREADY_TH, action)
        if action.state == State.CANCELLED:
            return GateOutcome(False, NOT_FOUND_TH, action)
        self._cancel(action, decided_by)
        return GateOutcome(True, CANCELLED_TH, action)

    def cancel_current(self, *, decided_by: Decider) -> None:
        p = self.current
        if p is not None:
            self._cancel(p, decided_by)

    def expire_due(self) -> list[PendingAction]:
        p = self._pending
        if p is not None and self._is_expired(p):
            self._cancel(p, "timeout")
            return [p]
        return []

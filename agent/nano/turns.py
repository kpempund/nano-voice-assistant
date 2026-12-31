"""Push-to-talk turn control: the RPC handlers behind start/end/cancel turn, confirm, apply
settings and new session."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable

from livekit.agents.llm import ChatContext

from nano.gate import Gate
from nano.metrics import TurnTimer
from nano.pc.ask import SERVER as PC_TASK
from nano.pc.shell import RUN
from nano.session_log import SessionLog
from nano.ui_events import UiEvents

logger = logging.getLogger(__name__)

RELEASE_TAIL_S = 0.2  # keep the mic open briefly after release so the last word is not clipped
MIN_HOLD_S = 0.3  # a shorter press is a tap, not something to transcribe
APOLOGY_TH = "ขออภัยครับ ระบบมีปัญหาชั่วคราว ลองพูดใหม่อีกครั้งนะครับ"
BAD_PAYLOAD = "error: bad payload"
APPLY_POLL_S = 0.1


class TurnController:
    def __init__(
        self,
        session,
        *,
        gate: Gate,
        events: UiEvents,
        new_log: Callable[[], SessionLog],
        timer: TurnTimer,
        on_new_session: Callable[[], Awaitable[str | None]] | None = None,
        commit_timeout_s: float = 2.5,
        stt_flush_s: float = 0.2,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        polite: Callable[[str], str] = lambda text: text,
        stop_task: Callable[[], Awaitable[bool]] | None = None,
        on_apply_settings: Callable[[], Awaitable[str | None]] | None = None,
    ) -> None:
        self._session = session
        self._gate = gate
        self._events = events
        self._new_log = new_log
        self._timer = timer
        self._on_new_session = on_new_session
        self._commit_timeout_s = commit_timeout_s
        self._stt_flush_s = stt_flush_s
        self._sleep = sleep
        self._clock = clock
        self.polite = polite
        self.stop_task = stop_task
        self._on_apply_settings = on_apply_settings
        self._switching = asyncio.Lock()  # a Save and New session must not switch at once
        self._waiting_to_apply: asyncio.Task | None = None
        self._turn_started_at: float | None = None
        self._writing_down = False
        self.log: SessionLog = new_log()

    @property
    def holding(self) -> bool:
        """You are speaking, or what you said is still being written down."""
        return self._turn_started_at is not None or self._writing_down

    async def start_turn(self) -> str:
        self._gate.note_turn_began()
        self._session.interrupt()
        self._session.clear_user_turn()
        self._session.input.set_audio_enabled(True)
        self._turn_started_at = self._clock()
        return "ok"

    async def end_turn(self) -> str:
        self._writing_down = True
        try:
            return await self._end_turn()
        finally:
            self._writing_down = False

    async def _end_turn(self) -> str:
        started, self._turn_started_at = self._turn_started_at, None
        if started is not None and self._clock() - started < MIN_HOLD_S:
            # an accidental tap: do not wait for a transcript that will never come
            self._session.input.set_audio_enabled(False)
            self._session.clear_user_turn()
            return ""
        await self._sleep(RELEASE_TAIL_S)
        self._session.input.set_audio_enabled(False)
        self._timer.mark("release")
        transcript = await self._session.commit_user_turn(
            transcript_timeout=self._commit_timeout_s, stt_flush_duration=self._stt_flush_s
        )
        self._timer.mark("transcript")
        transcript = transcript or ""
        if transcript.strip():  # an empty tap is not a turn
            self.log.start_turn(transcript)
        return transcript

    async def cancel_turn(self) -> str:
        self._turn_started_at = None
        self._session.input.set_audio_enabled(False)
        self._session.clear_user_turn()
        self.log.start_turn("", cancelled=True)
        return "ok"

    async def confirm_decision(self, payload: str) -> str:
        try:
            data = json.loads(payload)
            action_id, decision = str(data["action_id"]), data["decision"]
        except (ValueError, KeyError, TypeError):
            return BAD_PAYLOAD
        if decision == "approve":
            outcome = await self._gate.confirm(action_id, decided_by="ui")
            if outcome.action is not None and outcome.action.server != PC_TASK:  # tell the user how it went (done or failed)
                words = self.polite(outcome.message_th)
                if outcome.ok and outcome.action.tool in ("pc_task", RUN):  # it has only begun, or it printed the answer
                    words = outcome.action.result
                self._session.generate_reply(instructions=f"บอกผู้ใช้สั้นๆ ว่า {words}")
        elif decision == "cancel":
            outcome = self._gate.cancel(action_id, decided_by="ui")
            if outcome.ok and outcome.action.server != PC_TASK:  # or the model goes on waiting for an answer
                self._session.generate_reply(
                    instructions=f"บอกผู้ใช้สั้นๆ ว่า {self.polite(outcome.message_th)}")
        else:
            return BAD_PAYLOAD
        return "ok" if outcome.ok else f"error: {outcome.message_th.splitlines()[0]}"  # the rest is what a command printed

    async def stop_pc_task(self) -> str:
        if self.stop_task is not None:
            await self.stop_task()
        return "ok"

    async def apply_settings(self) -> str:
        """Use the saved settings now, keeping the conversation; "later" while a reply is under way,
        which switching would cut off. "no_model": the chosen recognizer is not installed."""
        if self._replying():
            if self._waiting_to_apply is None:
                self._waiting_to_apply = asyncio.create_task(self._apply_after_the_reply())
            return "later"
        return await self._apply() or "ok"

    def _replying(self) -> bool:
        session = self._session
        return session.agent_state in ("thinking", "speaking") or session.current_speech is not None

    async def _apply_after_the_reply(self) -> None:
        try:
            while self._replying():
                await self._sleep(APPLY_POLL_S)
        finally:
            self._waiting_to_apply = None  # a Save from here on needs its own turn
        # the page was answered "later", so what goes wrong now is sent to it
        try:
            await self._report(await self._apply())
        except Exception as exc:
            logger.exception("could not apply the saved settings")
            await self._events.error("apply_failed", str(exc)[:200])

    async def _apply(self) -> str | None:
        if self._on_apply_settings is None:
            return None
        async with self._switching:
            return await self._on_apply_settings()

    async def _report(self, outcome: str | None) -> None:
        if outcome == "no_model":
            await self._events.error("stt_unavailable", "the chosen recognizer is not installed")

    async def aclose(self) -> None:
        if (task := self._waiting_to_apply) is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def new_session(self) -> str:
        self._session.interrupt()
        await self.stop_pc_task()
        self._gate.cancel_current(decided_by="new_session")
        await self._session.current_agent.update_chat_ctx(ChatContext.empty())
        if self._on_new_session is not None:
            async with self._switching:
                outcome = await self._on_new_session()
            await self._report(outcome)
        self.log.close()
        self.log = self._new_log()
        return "ok"

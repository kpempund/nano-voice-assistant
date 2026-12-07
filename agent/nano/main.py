"""Minimal push-to-talk Nano agent (spike S5; design §5.1).

    uv run python -m nano.main dev
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import date

from livekit import agents, rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    APIConnectOptions,
    SessionConnectOptions,
    MetricsCollectedEvent,
    TurnHandlingOptions,
    metrics,
)
from livekit.agents.llm import ChatContext, ChatMessage, RawFunctionTool, StopResponse

from nano.config import load_settings
from nano.metrics import TurnTimer
from nano.persona import build_instructions
from nano.providers.openai_llm import make_llm
from nano.providers.paxa import make_tts
from nano.stt.typhoon import TyphoonSTT

logger = logging.getLogger("nano")

# S4 measures the real finalize latency; commit_timeout = p95 finalize x 2, min 2.0 s
COMMIT_TIMEOUT_S = 2.5  # S5: live finalize up to ~0.86 s + flush delivery ~0.35 s
STT_FLUSH_S = 0.2


class NanoAgent(Agent):
    def __init__(
        self,
        *,
        tools: list[RawFunctionTool] | None = None,
        user_name: str = "",
        on_user_turn: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(
            instructions=build_instructions(date.today(), user_name=user_name), tools=tools or []
        )
        self._on_user_turn = on_user_turn

    async def on_user_turn_completed(self, turn_ctx: ChatContext, new_message: ChatMessage) -> None:
        if not (new_message.text_content or "").strip():
            raise StopResponse()
        if self._on_user_turn is not None:
            self._on_user_turn()




def prewarm(proc: agents.JobProcess | None) -> None:
    """Import modules that otherwise load lazily on the first turn and block the event loop
    (S5: numpy.fft 11 s, jiter 0.1 s)."""
    import importlib

    for mod in (
        "numpy.fft",
        "jiter",
        "openai.lib.streaming.responses",  # the agent streams through the Responses API
        "openai.resources.responses",
    ):
        importlib.import_module(mod)


# AgentSession closes itself once unrecoverable errors exceed max_unrecoverable_errors (default 3;
# the STT count resets only on a transcript). With max_retry=0 every failed ASR connection is
# unrecoverable, so a down ASR would close the session within about one held turn. Make an outage
# fail the turn instead: the next turn works as soon as the ASR is back. (The cap is shared with
# llm/tts, whose counts reset when the agent speaks.)
MAX_UNRECOVERABLE_ERRORS = 1000


def session_connect_options() -> SessionConnectOptions:
    return SessionConnectOptions(
        # fail fast when the single-stream ASR is down/busy instead of ~6 s of retries
        stt_conn_options=APIConnectOptions(max_retry=0, timeout=5.0),
        max_unrecoverable_errors=MAX_UNRECOVERABLE_ERRORS,
    )


server = AgentServer(setup_fnc=prewarm)


@server.rtc_session()
async def entrypoint(ctx: agents.JobContext) -> None:
    s = load_settings()
    session = AgentSession(
        stt=TyphoonSTT(ws_url=s.asr_ws_url, latency_ms=s.asr_latency_ms, commit_timeout=COMMIT_TIMEOUT_S),
        llm=make_llm(s),
        tts=make_tts(s),
        turn_handling=TurnHandlingOptions(turn_detection="manual"),
        conn_options=session_connect_options(),
    )
    timer = TurnTimer()
    turn = {"n": 0, "llm_ttft_ms": None, "tts_ttfb_ms": None}

    @session.on("metrics_collected")
    def _on_metrics(ev: MetricsCollectedEvent) -> None:
        m = ev.metrics
        if isinstance(m, metrics.LLMMetrics) and turn["llm_ttft_ms"] is None:
            turn["llm_ttft_ms"] = round(m.ttft * 1000)
        elif isinstance(m, metrics.TTSMetrics) and turn["tts_ttfb_ms"] is None:
            turn["tts_ttfb_ms"] = round(m.ttfb * 1000)

    @session.on("error")
    def _on_error(ev) -> None:
        # an ASR/LLM/TTS failure fails the turn (the session stays open); make it visible
        logger.warning("%s: %s (recoverable=%s)", ev.error.type, ev.error.error, ev.error.recoverable)

    @session.on("agent_state_changed")
    def _on_state(ev) -> None:
        if ev.new_state == "speaking" and timer.has("release") and not timer.has("first_audio"):
            timer.mark("first_audio")
        elif ev.old_state == "speaking" and timer.has("first_audio") and not timer.has("logged"):
            # logged when speech ends: TTS metrics arrive after the first audio frame
            timer.mark("logged")
            logger.info(
                "turn_latency %s",
                json.dumps({"turn": turn["n"], **timer.summary(), "llm_ttft_ms": turn["llm_ttft_ms"], "tts_ttfb_ms": turn["tts_ttfb_ms"]}),
            )

    await session.start(agent=NanoAgent(), room=ctx.room)
    session.input.set_audio_enabled(False)

    @ctx.room.local_participant.register_rpc_method("start_turn")
    async def start_turn(data: rtc.RpcInvocationData) -> str:
        session.interrupt()
        session.clear_user_turn()
        session.input.set_audio_enabled(True)
        return "ok"

    @ctx.room.local_participant.register_rpc_method("end_turn")
    async def end_turn(data: rtc.RpcInvocationData) -> str:
        session.input.set_audio_enabled(False)
        turn["n"] += 1
        turn["llm_ttft_ms"] = turn["tts_ttfb_ms"] = None
        timer.mark("release")
        transcript = await session.commit_user_turn(
            transcript_timeout=COMMIT_TIMEOUT_S, stt_flush_duration=STT_FLUSH_S
        )
        timer.mark("transcript")
        logger.info("user_transcript %s", json.dumps({"turn": turn["n"], "text": transcript, **timer.summary()}, ensure_ascii=False))
        return transcript or ""

    @ctx.room.local_participant.register_rpc_method("cancel_turn")
    async def cancel_turn(data: rtc.RpcInvocationData) -> str:
        session.input.set_audio_enabled(False)
        session.clear_user_turn()
        return "ok"


if __name__ == "__main__":
    load_settings()  # loads repo-root .env so the worker sees LIVEKIT_* at startup; fails fast
    agents.cli.run_app(server)

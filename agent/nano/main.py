"""Minimal push-to-talk Nano agent (spike S5; design §5.1).

    uv run python -m nano.main dev
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from livekit import agents, rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    APIConnectOptions,
    APIStatusError,
    SessionConnectOptions,
    MetricsCollectedEvent,
    TurnHandlingOptions,
    metrics,
)
from livekit.agents.types import FlushSentinel
from livekit.agents.llm import ChatContext, ChatMessage, RawFunctionTool, StopResponse

from nano.announce import Announcer
from nano.api_client import UserSettings, fetch_user_settings, refresh_user_settings
from nano.config import Settings, load_settings
from nano.gate import Gate, PendingAction, State
from nano.mcp.client import McpClient, McpUnavailable
from nano.mcp.config import DEFAULT_CONFIG_PATH, McpServerConfig, load_mcp_config
from nano.metrics import TurnTimer
from nano.pc.ask import SERVER as PC_TASK
from nano.pc.ask import Asker
from nano.pc.link import PcLink
from nano.pc.quick import MailTaint, PcDeps, build_pc_tools, make_pc_executor
from nano.pc.shell import SERVER as SHELL
from nano.pc.shell import Commands, ShellDeps, build_shell_tools, make_shell_executor
from nano.pc.task import PcTasks
from nano.pc.worker import claude_signed_in
from nano.persona import build_instructions
from nano.providers.claude_code import is_pause
from nano.providers.llm_switch import SwitchableLLM, build_llm
from nano.providers.tts_switch import SwitchableTTS, build_tts
from nano.session_log import SessionLog
from nano.speech_style import polite
from nano.stt.asr import AsrSTT
from nano.tools import ToolDeps, build_tools, make_executor, route_executors
from nano.tts.thai_tokenizer import split_thai_sentences
from nano.turns import APOLOGY_TH, TurnController
from nano.ui_events import UiEvents, room_sink
from nano.warmup import warm_asr

logger = logging.getLogger("nano")

# S4 measures the real finalize latency; commit_timeout = p95 finalize x 2, min 2.0 s
COMMIT_TIMEOUT_S = 2.5  # S5: live finalize up to ~0.86 s + flush delivery ~0.35 s
STT_FLUSH_S = 0.2
BANGKOK = ZoneInfo("Asia/Bangkok")


def persona(user_name: str, particle: str, *, pc: bool, tasks: bool = False) -> str:
    # the container clock is UTC: "today" must be Bangkok's
    return build_instructions(
        datetime.now(BANGKOK).date(), user_name=user_name, particle=particle, pc=pc, tasks=tasks
    )


class NanoAgent(Agent):
    def __init__(
        self,
        *,
        tools: list[RawFunctionTool] | None = None,
        user_name: str = "",
        particle: str = "ครับ",
        pc: bool = False,
        tasks: bool = False,
        on_user_turn: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(
            instructions=persona(user_name, particle, pc=pc, tasks=tasks),
            tools=tools or [],
        )
        self._on_user_turn = on_user_turn

    async def on_user_turn_completed(self, turn_ctx: ChatContext, new_message: ChatMessage) -> None:
        if not (new_message.text_content or "").strip():
            raise StopResponse()
        if self._on_user_turn is not None:
            self._on_user_turn()

    async def llm_node(self, chat_ctx, tools, model_settings):
        async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
            yield FlushSentinel() if is_pause(chunk) else chunk




def prewarm(proc: agents.JobProcess | None) -> None:
    """Load what otherwise loads lazily on the first turn and blocks the event loop
    (S5: numpy.fft 11 s, jiter 0.1 s; PyThaiNLP's word dictionary 0.7 s and 69 MB)."""
    import importlib

    for mod in (
        "numpy.fft",
        "jiter",
        "openai.lib.streaming.responses",  # the agent streams through the Responses API
        "openai.resources.responses",
    ):
        importlib.import_module(mod)
    split_thai_sentences("สวัสดีครับ")  # the first word cut loads the dictionary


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


APOLOGY_MIN_GAP_S = 10.0
EXPIRY_TICK_S = 1.0
PC_CONNECT_S = 5.0


async def build_agent_tools(
    settings: Settings,
    cfg: McpServerConfig,
    *,
    events: UiEvents,
    log: Callable[[], SessionLog],
    polite: Callable[[str], str] = lambda text: text,
    pc: PcLink | None = None,
    taint: MailTaint | None = None,
    since_release: Callable[[], int | None] = lambda: None,
    say: Callable[[str], None] = lambda instructions: None,
    speak: Callable[..., None] = lambda text, still, heard: None,
) -> tuple[list[RawFunctionTool], Gate, McpClient, PcTasks | None, Callable[[], Awaitable[bool]]]:
    """Connect to workspace-mcp (down -> no Google tools) and build the gated tool set, with PC control if given.
    PC tasks need a Claude sign-in: `say` and `speak` are how they reach the user (see Announcer).
    The last item stops whatever works in the background."""
    client = McpClient(cfg)
    try:
        await client.connect()
        await events.health("google", True, "connected")
    except McpUnavailable as exc:
        logger.warning("workspace-mcp unavailable: %s", exc)
        await events.health("google", False, str(exc)[:200])
    deps = ToolDeps(client=client, cfg=cfg, gate=None, events=events, log=log, polite=polite)  # type: ignore[arg-type]
    executors = {cfg.name: make_executor(deps)}
    pc_tools: list[RawFunctionTool] = []
    tasks: PcTasks | None = None
    gate = Gate(route_executors(executors))
    deps.gate = gate
    commands: Commands | None = None

    async def stop_all() -> bool:
        return any(await asyncio.gather(*(work.stop() for work in (commands, tasks) if work is not None)))

    taint = taint or MailTaint()
    deps.on_mail_read = taint.mark
    if sys.platform == "win32":  # in the container there is nothing of the user's to change
        commands = Commands(events, log=log, taint=taint, say=say)
        shell = ShellDeps(
            gate=gate, events=events, log=log, commands=commands, stop_all=stop_all, polite=polite)
        executors[SHELL] = make_shell_executor(shell)
        pc_tools += build_shell_tools(shell)
    if pc is not None:
        pc_deps = PcDeps(
            link=pc, gate=gate, events=events, log=log, taint=taint, since_release=since_release, polite=polite,
            stop_all=stop_all)
        executors["pc"] = make_pc_executor(pc_deps)
        if claude_signed_in():
            asker = Asker(gate, events, speak=lambda text, still, heard: speak(polite(text), still, heard))
            executors[PC_TASK] = asker.execute
            pc.on_ask = asker
            pc_deps.tasks = tasks = PcTasks(pc, asker, events, log=log, say=lambda text: say(polite(text)))
        pc_tools += build_pc_tools(pc_deps)
    return build_tools(deps) + pc_tools, gate, client, tasks, stop_all


def stop_when_the_page_leaves(room, stop: Callable[[], Awaitable], spawn: Callable) -> None:
    """Nobody could answer a question or press Stop any more."""
    room.on("participant_disconnected", lambda _participant: spawn(stop()))


def error_code(err) -> str | None:
    """UI error code for a session error event, or None when it is not one of ours."""
    if err.type == "tts_error":
        exc = getattr(err, "error", None)
        if isinstance(exc, APIStatusError) and exc.status_code == 429:
            return "tts_rate_limited"
    if err.type == "llm_error":
        exc = getattr(err, "error", None)
        status = exc.status_code if isinstance(exc, APIStatusError) else None
        if status in (401, 403):
            return "llm_auth"
        if status in (402, 429):
            return "llm_limit"
    return err.type if err.type in ("stt_error", "llm_error", "tts_error") else None


def no_load() -> float:
    """By default the agent takes no new call while the CPU is above 70 %, which is meant for
    servers. This is the user's own PC: a game or a build must not make Nano go silent."""
    return 0.0


# One spare process (about 130 MB) is enough for one user; LiveKit keeps two on this machine.
# Its health page would listen on every network; only the container needs that.
server = AgentServer(
    setup_fnc=prewarm, num_idle_processes=1, load_fnc=no_load,
    host=os.environ.get("AGENT_HEALTH_HOST") or "127.0.0.1",
)


@server.rtc_session()
async def entrypoint(ctx: agents.JobContext) -> None:
    s = load_settings()
    cfg = load_mcp_config(
        DEFAULT_CONFIG_PATH, env={**os.environ, "WORKSPACE_MCP_URL": s.workspace_mcp_url}
    )[0]
    await ctx.connect()  # health events need the local participant, so connect before emitting
    events = UiEvents(room_sink(ctx.room))
    ctx.room.on("participant_connected", lambda _p: spawn(events.resend_health()))
    background: set[asyncio.Task] = set()

    def spawn(coro) -> None:
        task = asyncio.create_task(coro)
        background.add(task)
        task.add_done_callback(background.discard)

    async def warm() -> None:
        await events.health("asr", False, "warming")
        ok, detail = await warm_asr(s.asr_ws_url, user.stt_provider)
        await events.health("asr", ok, detail)

    user = await fetch_user_settings(s.api_url, UserSettings(display_name=s.user_display_name))
    spawn(warm())

    def speak(text: str) -> str:  # `user` is re-read on New session
        return polite(text, user.particle)

    current_log: list[SessionLog] = []  # shared with the tools; TurnController.new_session swaps it

    def log_config() -> dict:
        return {
            "stt": stt.model,
            "mcp": cfg.name,
            "llm": f"{active_llm.provider}/{active_llm.model}/{user.effort}",
            "tts": f"{active_tts.provider}/{active_tts.model}",
        }

    def new_log() -> SessionLog:
        log = SessionLog(
            Path(s.sessions_dir),
            config=log_config(),
            now=lambda: datetime.now(BANGKOK),
        )
        current_log[:] = [log]
        return log

    def safe_log(fn: Callable, *args, **kwargs) -> None:
        try:
            fn(*args, **kwargs)
        except OSError:
            logger.warning("session log write failed", exc_info=True)

    timer = TurnTimer()
    taint = MailTaint()
    pc = PcLink(s.nano_pc_url, s.nano_pc_token, events) if s.nano_pc_token else None
    if pc is not None:
        try:
            await asyncio.wait_for(pc.refresh(), PC_CONNECT_S)
        except asyncio.TimeoutError:
            logger.warning("pc-control did not answer within %s s", PC_CONNECT_S)
        spawn(pc.watch())
    announcer: Announcer | None = None  # needs the session, which needs the tools

    tools, gate, mcp_client, tasks, stop_all = await build_agent_tools(
        s, cfg, events=events, log=lambda: current_log[0], polite=speak,
        pc=pc, taint=taint, since_release=lambda: timer.since("release"),
        say=lambda text: announcer.say(text),
        speak=lambda text, still, heard: announcer.speak(text, still=still, heard=heard),
    )

    def on_gate_change(action: PendingAction) -> None:
        safe_log(current_log[0].upsert_pending, action)
        if action.state != State.PENDING:  # the proposal itself went out as a `confirm` event
            spawn(events.confirm_update(action))

    gate.on_change(on_gate_change)

    async def tick_expiry() -> None:
        while True:
            await asyncio.sleep(EXPIRY_TICK_S)
            gate.expire_due()

    ticker = asyncio.create_task(tick_expiry())

    turn: dict = {"llm_ttft_ms": None, "tts_first_ms": None, "agent_text": ""}

    def on_first_audio(ms: int) -> None:
        if turn["tts_first_ms"] is None:
            turn["tts_first_ms"] = ms

    def on_user_turn() -> None:
        gate.note_user_turn()
        taint.clear()

    agent = NanoAgent(
        tools=tools,
        user_name=user.display_name,
        particle=user.particle,
        pc=pc is not None,
        tasks=tasks is not None,
        on_user_turn=on_user_turn,
    )
    active_llm = SwitchableLLM(
        lambda u: build_llm(
            s, u, instructions=agent.instructions, tools=tools, taint=taint), user
    )

    active_tts = SwitchableTTS(
        lambda u: build_tts(s, u, on_first_audio=on_first_audio), user
    )

    stt = AsrSTT(
        ws_url=s.asr_ws_url, model=user.stt_provider, boost=user.stt_boost,
        commit_timeout=COMMIT_TIMEOUT_S,
    )

    def llm_choice() -> tuple:  # what a running LLM was built from
        return user.llm_provider, user.model, user.effort, agent.instructions

    async def apply_user_choice(*, new_conversation: bool) -> str | None:
        """"no_model" when the chosen recognizer is not installed; the old one stays."""
        nonlocal user
        before, recognizer = llm_choice(), user.stt_provider
        user = await refresh_user_settings(
            s.api_url, user, default_name=s.user_display_name, strict=not new_conversation)
        await agent.update_instructions(
            persona(user.display_name, user.particle, pc=pc is not None, tasks=tasks is not None))
        if new_conversation or llm_choice() != before:
            active_llm.switch(user)  # builds from agent.instructions
        active_tts.switch(user)
        if not await stt.available(user.stt_provider):
            return "no_model"
        stt.configure(user.stt_provider, user.stt_boost)
        if user.stt_provider != recognizer:
            spawn(warm())  # the server swaps models now, not during the next turn
        return None

    async def apply_saved_settings() -> str | None:
        outcome = await apply_user_choice(new_conversation=False)
        safe_log(controller.log.set_config, log_config())
        return outcome

    session = AgentSession(
        stt=stt,
        llm=active_llm,
        tts=active_tts,
        turn_handling=TurnHandlingOptions(turn_detection="manual"),
        conn_options=session_connect_options(),
    )
    controller = TurnController(
        session, gate=gate, events=events, new_log=new_log, timer=timer,
        commit_timeout_s=COMMIT_TIMEOUT_S, stt_flush_s=STT_FLUSH_S, on_new_session=lambda: apply_user_choice(new_conversation=True), polite=speak,
        stop_task=stop_all, on_apply_settings=apply_saved_settings,
    )
    announcer = Announcer(session, holding=lambda: controller.holding)
    stop_when_the_page_leaves(ctx.room, controller.stop_pc_task, spawn)

    @session.on("metrics_collected")
    def _on_metrics(ev: MetricsCollectedEvent) -> None:
        m = ev.metrics
        if isinstance(m, metrics.LLMMetrics) and turn["llm_ttft_ms"] is None:
            turn["llm_ttft_ms"] = round(m.ttft * 1000)

    last_apology = [float("-inf")]

    @session.on("error")
    def _on_error(ev) -> None:
        err = ev.error
        # an ASR/LLM/TTS failure fails the turn (the session stays open); make it visible
        logger.warning("%s: %s (recoverable=%s)", err.type, err.error, err.recoverable)
        code = error_code(err)
        if code is None:
            return
        spawn(events.error(code, str(err.error)[:200]))
        now = time.monotonic()
        if (
            code in ("stt_error", "llm_error", "llm_auth", "llm_limit")
            and err.recoverable is False
            and now - last_apology[0] >= APOLOGY_MIN_GAP_S
        ):
            last_apology[0] = now
            session.say(speak(APOLOGY_TH))

    @session.on("conversation_item_added")
    def _on_item(ev) -> None:
        item = ev.item
        if getattr(item, "role", None) != "assistant" or not item.text_content:
            return
        turn["agent_text"] = f"{turn['agent_text']} {item.text_content}".strip()
        safe_log(controller.log.set_agent, turn["agent_text"], interrupted=item.interrupted)

    @session.on("agent_state_changed")
    def _on_state(ev) -> None:
        if ev.new_state == "speaking" and timer.has("release") and not timer.has("first_audio"):
            timer.mark("first_audio")
        elif ev.old_state == "speaking" and timer.has("first_audio") and not timer.has("logged"):
            # logged when speech ends: TTS metrics arrive after the first audio frame
            timer.mark("logged")
            summary = timer.summary()
            latency = {
                "asr_ms": summary.get("asr_ms"),
                "llm_ttft_ms": turn["llm_ttft_ms"],
                "tts_first_ms": turn["tts_first_ms"],
                "total_ms": summary.get("total_ms"),
            }
            logger.info("turn_latency %s", latency)
            safe_log(controller.log.set_latency, **latency)
            spawn(events.latency(**latency))

    async def shutdown() -> None:
        await controller.aclose()
        await controller.stop_pc_task()
        await announcer.aclose()
        ticker.cancel()
        for task in list(background):
            task.cancel()
        safe_log(controller.log.close)
        await mcp_client.aclose()
        if pc is not None:
            await pc.aclose()
        await active_llm.aclose()
        await active_tts.aclose()

    ctx.add_shutdown_callback(shutdown)

    await session.start(
        agent=agent,
        room=ctx.room,
    )
    session.input.set_audio_enabled(False)

    rpc = ctx.room.local_participant.register_rpc_method

    @rpc("start_turn")
    async def start_turn(data: rtc.RpcInvocationData) -> str:
        return await controller.start_turn()

    @rpc("end_turn")
    async def end_turn(data: rtc.RpcInvocationData) -> str:
        turn.update(llm_ttft_ms=None, tts_first_ms=None, agent_text="")
        return await controller.end_turn()

    @rpc("cancel_turn")
    async def cancel_turn(data: rtc.RpcInvocationData) -> str:
        return await controller.cancel_turn()

    @rpc("confirm_decision")
    async def confirm_decision(data: rtc.RpcInvocationData) -> str:
        return await controller.confirm_decision(data.payload)

    @rpc("stop_pc_task")
    async def stop_pc_task(data: rtc.RpcInvocationData) -> str:
        return await controller.stop_pc_task()

    @rpc("apply_settings")
    async def apply_settings(data: rtc.RpcInvocationData) -> str:
        return await controller.apply_settings()

    @rpc("new_session")
    async def new_session(data: rtc.RpcInvocationData) -> str:
        return await controller.new_session()


if __name__ == "__main__":
    load_settings()  # loads repo-root .env so the worker sees LIVEKIT_* at startup; fails fast
    agents.cli.run_app(server)

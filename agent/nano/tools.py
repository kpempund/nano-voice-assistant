"""Agent tools: workspace-mcp reads, gated writes, and the confirm/cancel voice tools."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from livekit.agents import RunContext
from livekit.agents.llm import RawFunctionTool, ToolError, function_tool

from nano.gate import Executor, Gate, PendingAction, UnsupportedAction, summarize
from nano.gate.summaries import MissingDetails
from nano.mcp.client import McpClient, McpUnavailable
from nano.mcp.config import McpServerConfig
from nano.mcp.schemas import call_args, model_schema
from nano.mcp.shaping import is_auth_required, parse_email_items, parse_event_items, shape_result
from nano.pc.ask import SERVER as PC_TASK
from nano.pc.shell import RUN
from nano.session_log import SessionLog
from nano.ui_events import UiEvents

log = logging.getLogger(__name__)

FALLBACK_FILLER = "ขอเช็คให้สักครู่ครับ"
FALLBACK_FILLER_DELAY_S = 1.2
GOOGLE_UNAVAILABLE_TH = "ตอนนี้ผมเชื่อมต่อ Google ไม่ได้ครับ ลองเชื่อมต่อใหม่ที่หน้า Connections นะครับ"
UNSUPPORTED_TH = "รายการนี้ผมยังทำให้ไม่ได้ครับ"

_CARD_PARSERS = {"events": parse_event_items, "emails": parse_email_items}


@dataclass
class ToolDeps:
    client: McpClient
    cfg: McpServerConfig
    gate: Gate
    events: UiEvents
    log: Callable[[], SessionLog]  # current log (new_session swaps it); call at use time
    polite: Callable[[str], str] = lambda text: text  # our fixed Thai lines, in the chosen particle
    on_mail_read: Callable[[], None] | None = None


async def _call_mcp(deps: ToolDeps, name: str, args: dict) -> str:
    """Call the MCP tool; auth-required and unreachable server become ToolError(GOOGLE_UNAVAILABLE_TH)."""
    try:
        raw = await deps.client.call(name, args)
    except ToolError as exc:
        if not is_auth_required(str(exc)):
            raise
        raw = str(exc)
    except McpUnavailable as exc:
        await deps.events.health("google", False, str(exc)[:200])
        raise ToolError(deps.polite(GOOGLE_UNAVAILABLE_TH)) from exc
    if is_auth_required(raw):
        await deps.events.health("google", False, "authorization required")
        raise ToolError(deps.polite(GOOGLE_UNAVAILABLE_TH))
    return raw


def _shape(deps: ToolDeps, name: str, raw: str) -> str:
    return shape_result(raw, domain=deps.cfg.tools[name], max_chars=deps.cfg.max_chars(name))


def make_executor(deps: ToolDeps) -> Executor:
    async def execute(action: PendingAction) -> str:
        # Only reachable through Gate.confirm (PENDING -> EXECUTING).
        return _shape(deps, action.tool, await _call_mcp(deps, action.tool, action.args))

    return execute


def route_executors(by_server: dict[str, Executor]) -> Executor:
    """One gate, several places an approved action can go."""

    async def execute(action: PendingAction) -> str:
        return await by_server[action.server](action)

    return execute


async def _emit_card(deps: ToolDeps, name: str, raw: str) -> None:
    card = deps.cfg.ui_cards.get(name)
    if not card:
        return
    try:
        items = _CARD_PARSERS[card](raw)
    except Exception:
        log.warning("card parser for %s failed; skipping card", name, exc_info=True)
        return
    await deps.events.card(card, items)


def _read_tool(deps: ToolDeps, name: str, schema: dict) -> RawFunctionTool:
    async def handler(raw_arguments: dict, ctx: RunContext) -> str:
        args = call_args(name, raw_arguments)
        await deps.events.tool_call(name, "running")
        try:
            started = time.monotonic()
            async with ctx.with_filler(deps.polite(FALLBACK_FILLER), delay=FALLBACK_FILLER_DELAY_S):
                raw = await _call_mcp(deps, name, args)
            ms = round((time.monotonic() - started) * 1000)
            if deps.on_mail_read and deps.cfg.tools[name] == "mail":
                deps.on_mail_read()
            shaped = _shape(deps, name, raw)
            await _emit_card(deps, name, raw)
            deps.log().add_tool_call(
                server=deps.cfg.name, tool=name, args=args, result_chars=len(shaped), ms=ms
            )
        except Exception:
            await deps.events.tool_call(name, "error")
            raise
        await deps.events.tool_call(name, "done")
        return shaped

    return function_tool(handler, raw_schema=schema)


def _write_tool(deps: ToolDeps, name: str, schema: dict) -> RawFunctionTool:
    async def handler(raw_arguments: dict, ctx: RunContext) -> str:
        args = call_args(name, raw_arguments)
        try:
            summary_th, details = summarize(name, args)
        except MissingDetails as exc:
            raise ToolError(deps.polite(str(exc))) from exc
        except UnsupportedAction as exc:
            raise ToolError(deps.polite(UNSUPPORTED_TH)) from exc
        action = deps.gate.propose(
            server=deps.cfg.name, tool=name, args=args, summary_th=summary_th, details=details
        )
        await deps.events.confirm(action)
        return (
            f"รอการยืนยัน (action_id={action.id}): {action.summary_th} "
            "ทวนรายละเอียดให้ผู้ใช้สั้นๆ แล้วถามว่ายืนยันไหม"
        )

    return function_tool(handler, raw_schema=schema)


def _gate_tools(deps: ToolDeps) -> list[RawFunctionTool]:
    id_schema = {
        "type": "object",
        "properties": {"action_id": {"type": "string", "description": "ไม่ใส่ = รายการที่รออยู่ตอนนี้"}},
    }

    def wanted(raw_arguments: dict) -> str:
        current = deps.gate.current
        return str(raw_arguments.get("action_id") or (current.id if current else ""))

    async def confirm(raw_arguments: dict, ctx: RunContext) -> str:
        ctx.disallow_interruptions()
        outcome = await deps.gate.confirm(wanted(raw_arguments), decided_by="voice")
        if outcome.ok and outcome.action is not None and outcome.action.result:
            if outcome.action.server == PC_TASK or outcome.action.tool in ("pc_task", RUN):  # not done, or it says so itself
                return outcome.action.result
            return f"{deps.polite(outcome.message_th)}\n{outcome.action.result}"
        return deps.polite(outcome.message_th)

    async def cancel(raw_arguments: dict, ctx: RunContext) -> str:
        outcome = deps.gate.cancel(wanted(raw_arguments), decided_by="voice")
        return deps.polite(outcome.message_th)

    return [
        function_tool(confirm, raw_schema={
            "name": "confirm_pending_action",
            "description": "ยืนยันและทำรายการที่รอยืนยัน หลังผู้ใช้ตอบรับชัดเจนเท่านั้น",
            "parameters": id_schema,
        }),
        function_tool(cancel, raw_schema={
            "name": "cancel_pending_action",
            "description": "ยกเลิกรายการที่รอยืนยัน เมื่อผู้ใช้ปฏิเสธหรือเปลี่ยนใจ",
            "parameters": id_schema,
        }),
    ]


def build_tools(deps: ToolDeps) -> list[RawFunctionTool]:
    tools: list[RawFunctionTool] = []
    for name in deps.client.available_tools():
        description, server_schema = deps.client.describe(name)
        schema = model_schema(name, description, server_schema)
        make = _write_tool if name in deps.cfg.write_tools else _read_tool
        tools.append(make(deps, name, schema))
    return tools + _gate_tools(deps)

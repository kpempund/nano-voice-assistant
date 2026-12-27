"""`pc_quick`: one action on this PC, fully known from what the user said, done at once."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from livekit.agents import RunContext
from livekit.agents.llm import RawFunctionTool, ToolError, function_tool

from nano.gate import Executor, Gate, GateFailure, PendingAction
from nano.mcp.client import McpUncertain, McpUnavailable
from nano.pc.link import PcApp, PcLink
from nano.session_log import SessionLog
from nano.ui_events import UiEvents

log = logging.getLogger(__name__)

MEDIA_COMMANDS = ("play", "pause", "next", "previous")
VOLUME_COMMANDS = ("up", "down", "mute", "unmute", "set")
FILLER = "สักครู่ครับ"
FILLER_DELAY_S = 1.2

DESCRIPTION = """\
สั่งงานคอมพิวเตอร์ของผู้ใช้ทันที เปิดแอป คุมเพลง ปรับเสียง หรือพิมพ์ข้อความตามที่ผู้ใช้บอก
หยุดเพลง → action=media command=pause | เล่นเพลงต่อ → action=media command=play (เพลงเดิมที่หยุดไว้) | \
เพลงถัดไป → action=media command=next
เบาเสียงหน่อย → action=volume command=down | ดังไป (เสียงดังเกินไป ต้องลดลง) → action=volume command=down | \
เสียงเบาไป (ต้องเพิ่มขึ้น) → action=volume command=up | ปรับเสียงเป็นสามสิบ → action=volume command=set level=30
เปิดวีเอสโค้ด → action=open_app app=vscode | พิมพ์ในวีเอสโค้ดว่า … → action=type_text app=vscode text=…"""

# {app} and {typed} come from the program's answer
MESSAGES = {
    "offline": "โปรแกรมควบคุมคอมไม่ได้เปิดอยู่ครับ",
    "uncertain": "การเชื่อมต่อหลุดระหว่างทำ ไม่แน่ใจว่าสำเร็จไหม ให้ผู้ใช้ดูที่จอ ห้ามทำซ้ำเอง",
    "nothing_playing": "ตอนนี้ไม่มีเพลงให้สั่งครับ",
    "unknown_app": "แอปนี้ไม่อยู่ในรายการที่อนุญาตครับ",
    "not_installed": "เปิด {app} ไม่สำเร็จครับ",
    "open_timeout": "สั่งเปิด {app} แล้ว แต่ยังไม่ขึ้นมา อาจยังเปิดไม่เสร็จ ให้ผู้ใช้รอดูที่จอครับ",
    "front_refused": "Windows ไม่ให้เอา {app} ขึ้นมาข้างหน้า ให้ผู้ใช้กดที่แถบงานครับ",
    "cannot_type": "แอปนี้เปิดได้อย่างเดียว พิมพ์ให้ไม่ได้ครับ",
    "not_running": "{app} ยังไม่ได้เปิดครับ",
    "no_text_field": "ไม่เห็นช่องพิมพ์ใน {app} ให้ผู้ใช้คลิกช่องที่ต้องการก่อนครับ",
    "password_field": "ช่องนี้เป็นช่องรหัสผ่าน พิมพ์ให้ไม่ได้ครับ",
    "too_long": "ข้อความยาวเกินหนึ่งพันตัวอักษรครับ",
    "window_changed": "มีหน้าต่างอื่นขึ้นมาข้างหน้า เลยยังไม่ได้พิมพ์ครับ",
    "keys_held": "มีปุ่มถูกกดค้างอยู่ ให้ผู้ใช้ปล่อยปุ่มก่อนครับ",
    "stopped": "หยุดแล้วครับ",
}
PARTLY = "หยุดพิมพ์กลางคัน พิมพ์ไปแล้ว {typed} ตัวอักษรครับ ห้ามพิมพ์ซ้ำตั้งแต่ต้น"
FAILED = "ทำไม่สำเร็จครับ"


class MailTaint:
    """On from when Nano reads mail until the user speaks again: mail may carry hidden instructions."""

    def __init__(self) -> None:
        self.active = False

    def mark(self) -> None:
        self.active = True

    def clear(self) -> None:
        self.active = False


@dataclass
class PcDeps:
    link: PcLink
    gate: Gate
    events: UiEvents
    log: Callable[[], SessionLog]
    taint: MailTaint
    since_release: Callable[[], int | None]  # ms since the talk key was let go
    polite: Callable[[str], str] = lambda text: text  # our fixed Thai lines, in the chosen particle


def _text(args: dict, name: str, missing: str) -> str:
    value = str(args.get(name) or "").strip()
    if not value:
        raise ToolError(missing)
    return value


def _command(args: dict, allowed: tuple[str, ...]) -> str:
    command = args.get("command")
    if command not in allowed:
        raise ToolError(f"action={args['action']} ใช้ command ได้แค่ {', '.join(allowed)}")
    return command


def _to_call(args: dict) -> tuple[str, dict]:
    """The program's tool and its arguments, or ToolError saying what to fix."""
    match args.get("action"):
        case "media":
            return "media", {"command": _command(args, MEDIA_COMMANDS)}
        case "volume":
            command = _command(args, VOLUME_COMMANDS)
            if command != "set":
                return "volume", {"command": command}
            try:
                level = int(args.get("level"))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                level = -1
            if not 0 <= level <= 100:
                raise ToolError("command=set ต้องมี level ตั้งแต่ 0 ถึง 100")
            return "volume", {"command": command, "level": level}
        case "open_app":
            return "open_app", {"app": _text(args, "app", "ยังไม่รู้ว่าแอปไหน ให้ถามผู้ใช้")}
        case "type_text":
            return "type_text", {
                "app": _text(args, "app", "ยังไม่รู้ว่าให้พิมพ์ในแอปไหน ให้ถามผู้ใช้"),
                "text": _text(args, "text", "ยังไม่รู้ว่าจะพิมพ์อะไร ให้ถามผู้ใช้"),
            }
    raise ToolError("action ต้องเป็น open_app, media, volume หรือ type_text")


def _loggable(tool: str, args: dict) -> dict:
    shown = {"action": tool, **args}
    if "text" in shown:
        shown["text_chars"] = len(shown.pop("text"))
    return shown


async def _perform(deps: PcDeps, tool: str, args: dict) -> tuple[bool, str]:
    """Do it, show it, log it. Returns whether it worked and what to tell the model."""
    step = "_".join(["pc", tool, *([args["command"]] if "command" in args else [])])
    await deps.events.tool_call(step, "running")
    started = time.monotonic()
    try:
        result = await deps.link.call(tool, args)
    except McpUncertain:
        result = {"ok": False, "code": "uncertain"}
    except McpUnavailable:
        result = {"ok": False, "code": "offline"}
    except BaseException:
        await deps.events.tool_call(step, "error")
        raise
    ok, code = bool(result.get("ok")), result.get("code", "")
    ms = round((time.monotonic() - started) * 1000)
    log.info("pc_latency %s", {
        "action": " ".join([tool, *([args["command"]] if "command" in args else [])]), "code": code,
        "release_to_done_ms": deps.since_release()})
    if ok:
        details = [f"{k}={v}" for k, v in result.items() if k not in ("ok", "code")]
        message = " ".join(["ทำแล้ว", *details])
    else:
        words = PARTLY if result.get("typed") else MESSAGES.get(code, FAILED)
        message = deps.polite(words).format(app=result.get("app", "แอปนี้"), typed=result.get("typed"))
    deps.log().add_tool_call(
        server="pc", tool="pc_quick", args=_loggable(tool, args), result_chars=len(message), ms=ms)
    await deps.events.tool_call(step, "done" if ok else "error")
    return ok, message


def make_pc_executor(deps: PcDeps) -> Executor:
    async def execute(action: PendingAction) -> str:
        # Only reachable through Gate.confirm (PENDING -> EXECUTING).
        ok, message = await _perform(deps, action.tool, action.args)
        if not ok:
            raise GateFailure(message)
        return message

    return execute


def _schema(apps: list[PcApp]) -> dict:
    lines = [DESCRIPTION]
    if apps:
        lines.append("แอปที่ใช้ได้: " + ", ".join(
            f"{a.id} ({a.thai[0] if a.thai else a.name}){'' if a.can_type else ' เปิดได้อย่างเดียว'}" for a in apps)
            + "\nแอปอื่นนอกรายการนี้เปิดไม่ได้ ให้บอกผู้ใช้ตรงๆ ห้ามเปิดแอปอื่นแทน")
    return {
        "name": "pc_quick",
        "description": "\n".join(lines),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["open_app", "media", "volume", "type_text"]},
                # not an enum: forced to choose, a model opens VS Code when asked for Notepad
                "app": {"type": "string", "description": "แอปที่ผู้ใช้บอก ถ้าอยู่ในรายการให้ใช้ชื่อในรายการ"},
                "command": {"type": "string", "enum": [*MEDIA_COMMANDS, *VOLUME_COMMANDS]},
                "level": {"type": "integer", "description": "0 ถึง 100 ใช้กับ command=set เท่านั้น"},
                "text": {"type": "string", "description": "ข้อความที่จะพิมพ์ ตามที่ผู้ใช้พูด"},
            },
            "required": ["action"],
        },
    }


def build_pc_tools(deps: PcDeps) -> list[RawFunctionTool]:
    names = {a.id: a.name for a in deps.link.apps}

    async def pc_quick(raw_arguments: dict, ctx: RunContext) -> str:
        tool, args = _to_call(raw_arguments)
        if tool == "type_text" and deps.taint.active:
            app = names.get(args["app"], args["app"])
            action = deps.gate.propose(
                server="pc", tool=tool, args=args, summary_th=f"พิมพ์ข้อความใน {app}",
                details={"app": app, "text": args["text"]})
            await deps.events.confirm(action)
            return (f"รอการยืนยัน (action_id={action.id}): {action.summary_th} "
                    "ทวนข้อความให้ผู้ใช้สั้นๆ แล้วถามว่ายืนยันไหม")
        async with ctx.with_filler(deps.polite(FILLER), delay=FILLER_DELAY_S):
            return (await _perform(deps, tool, args))[1]

    return [function_tool(pc_quick, raw_schema=_schema(deps.link.apps))]

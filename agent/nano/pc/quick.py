"""What the model can do on this PC: `pc_quick`, one action known from what the user said and done at once,
and `pc_task`, which starts longer work inside one app."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from livekit.agents import RunContext
from livekit.agents.llm import RawFunctionTool, ToolError, function_tool

from nano.gate import Executor, Gate, GateFailure, PendingAction
from nano.mcp.client import McpUncertain, McpUnavailable
from nano.pc.link import PcApp, PcLink
from nano.session_log import SessionLog
from nano.ui_events import UiEvents

if TYPE_CHECKING:
    from nano.pc.task import PcTasks

log = logging.getLogger(__name__)

MEDIA_COMMANDS = ("play", "pause", "next", "previous")
VOLUME_COMMANDS = ("up", "down", "mute", "unmute", "set")
ALLOW = "_allow"  # in a gate action only: what your yes allows. Never comes from the model.
FILLER = "สักครู่ครับ"
FILLER_DELAY_S = 1.2

DESCRIPTION = """\
สั่งงานคอมพิวเตอร์ของผู้ใช้ทันที เปิดแอป คุมเพลง ปรับเสียง หรือพิมพ์ข้อความตามที่ผู้ใช้บอก
หยุดเพลง → action=media command=pause | เล่นเพลงต่อ → action=media command=play (เพลงเดิมที่หยุดไว้) | \
เพลงถัดไป → action=media command=next
เบาเสียงหน่อย → action=volume command=down | ดังไป (เสียงดังเกินไป ต้องลดลง) → action=volume command=down | \
เสียงเบาไป (ต้องเพิ่มขึ้น) → action=volume command=up | ปรับเสียงเป็นสามสิบ → action=volume command=set level=30
เปิดวีเอสโค้ด → action=open_app app=vscode | พิมพ์ในวีเอสโค้ดว่า … → action=type_text app=vscode text=…"""

STOP_DESCRIPTION = "หยุดก่อน หรือ พอแล้ว ขณะที่งาน pc_task กำลังทำ → action=stop_task"

TASK_DESCRIPTION = """\
ทำงานหลายขั้นตอนในแอปเดียวแทนผู้ใช้ ใช้ได้กับทุกแอปที่ติดตั้งไว้ app คือชื่อแอปภาษาอังกฤษ \
เมื่อต้องดูหน้าจอก่อนถึงจะรู้ว่ากดอะไรต่อ เช่น ค้นหาแล้วเปิดเพลง เปิดแชตแล้วร่างข้อความ
หาเพลงคิดฮอดของบอดี้สแลมในสปอติฟายแล้วเปิด → app=spotify goal=ค้นหาเพลงคิดฮอดของ Bodyslam แล้วเล่น
ร่างข้อความในไลน์ถึงแม่ว่าใกล้ถึงแล้ว → app=line goal=เปิดแชตแม่ แล้วร่างข้อความ "ใกล้ถึงแล้ว"
ถ้าทำได้ด้วย pc_quick คำสั่งเดียว เช่น หยุดเพลง เปิดแอป ให้ใช้ pc_quick
งานเริ่มแล้วจะทำต่อเบื้องหลัง ระบบจะบอกผลเอง ห้ามบอกว่าเสร็จแล้ว ส่งข้อความให้ไม่ได้ ร่างให้ได้อย่างเดียว"""
TASK = "pc_task"
MAX_GOAL = 300
STARTED = "เริ่มแล้ว กำลังทำอยู่เบื้องหลัง บอกผู้ใช้สั้นๆ ว่ากำลังทำให้"
STOPPED = "หยุดงานแล้วครับ"
NO_TASK = "ไม่มีงานที่กำลังทำอยู่ครับ"

# {app} and {typed} come from the program's answer
MESSAGES = {
    "offline": "โปรแกรมควบคุมคอมไม่ได้เปิดอยู่ครับ",
    "uncertain": "การเชื่อมต่อหลุดระหว่างทำ ไม่แน่ใจว่าสำเร็จไหม ให้ผู้ใช้ดูที่จอ ห้ามทำซ้ำเอง",
    "nothing_playing": "ตอนนี้ไม่มีเพลงให้สั่งครับ",
    "unknown_app": "ไม่พบแอปนี้ในเครื่องครับ",
    "never_app": "แอปนี้ควบคุมให้ไม่ได้ครับ เพื่อความปลอดภัย",
    "needs_ok": "ยังไม่ได้อนุญาตให้ใช้ {app} ครับ ให้ผู้ใช้สั่งอีกครั้ง",
    "not_installed": "เปิด {app} ไม่สำเร็จครับ",
    "open_timeout": "สั่งเปิด {app} แล้ว แต่ยังไม่ขึ้นมา อาจยังเปิดไม่เสร็จ ให้ผู้ใช้รอดูที่จอครับ",
    "front_refused": "Windows ไม่ให้เอา {app} ขึ้นมาข้างหน้า ให้ผู้ใช้กดที่แถบงานครับ",
    "not_running": "{app} ยังไม่ได้เปิดครับ",
    "no_text_field": "ไม่เห็นช่องพิมพ์ใน {app} ให้ผู้ใช้คลิกช่องที่ต้องการก่อนครับ",
    "password_field": "ช่องนี้เป็นช่องรหัสผ่าน พิมพ์ให้ไม่ได้ครับ",
    "too_long": "ข้อความยาวเกินหนึ่งพันตัวอักษรครับ",
    "window_changed": "มีหน้าต่างอื่นขึ้นมาข้างหน้า เลยยังไม่ได้พิมพ์ครับ",
    "keys_held": "มีปุ่มถูกกดค้างอยู่ ให้ผู้ใช้ปล่อยปุ่มก่อนครับ",
    "stopped": "หยุดแล้วครับ",
}
CLOSE = "ไม่พบแอปชื่อนี้ ที่ชื่อใกล้เคียงคือ {close} ให้ถามผู้ใช้ว่าแอปไหน ห้ามเลือกเอง"
PARTLY = "หยุดพิมพ์กลางคัน พิมพ์ไปแล้ว {typed} ตัวอักษรครับ ห้ามพิมพ์ซ้ำตั้งแต่ต้น"
FAILED = "ทำไม่สำเร็จครับ"


class MailTaint:
    """What Nano has read since the user last spoke. Mail, files and web pages may carry hidden instructions."""

    def __init__(self) -> None:
        self.clear()

    def mark(self, *, private: bool = True) -> None:
        self.active = True
        self.private = self.private or private  # also the user's own content: a web address could carry it out

    def clear(self) -> None:
        self.active = self.private = False


@dataclass
class PcDeps:
    link: PcLink
    gate: Gate
    events: UiEvents
    log: Callable[[], SessionLog]
    taint: MailTaint
    since_release: Callable[[], int | None]  # ms since the talk key was let go
    polite: Callable[[str], str] = lambda text: text  # our fixed Thai lines, in the chosen particle
    tasks: PcTasks | None = None  # None: no Claude to do them
    stop_all: Callable[[], Awaitable[bool]] | None = None  # also ends a running command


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


def explain(result: dict, polite: Callable[[str], str]) -> str:
    """What to tell the model about a refusal."""
    if close := result.get("close"):
        return CLOSE.format(close=", ".join(close))
    words = PARTLY if result.get("typed") else MESSAGES.get(result.get("code", ""), FAILED)
    return polite(words).format(app=result.get("app", "แอปนี้"), typed=result.get("typed"))


async def ask_to_allow(deps: PcDeps, app: str, use: str, *, tool: str, args: dict, summary: str) -> str | None:
    """The question to put to the user, when this app was never allowed; None when nothing stands in the way."""
    try:
        found = await deps.link.call("find_app", {"app": app, "use": use})
    except McpUnavailable:
        return None  # the action itself will say so
    if found.get("code") != "needs_ok":
        return None
    action = deps.gate.propose(
        server="pc", tool=tool, args={**args, ALLOW: {"id": found["id"], "use": use}},
        summary_th=summary.format(app=found["app"]), details={"app": found["app"]})
    await deps.events.confirm(action)
    return f"รอการยืนยัน (action_id={action.id}): {action.summary_th} เป็นครั้งแรก ถามผู้ใช้ว่าอนุญาตไหม"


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
        message = explain(result, deps.polite)
    deps.log().add_tool_call(
        server="pc", tool="pc_quick", args=_loggable(tool, args), result_chars=len(message), ms=ms)
    await deps.events.tool_call(step, "done" if ok else "error")
    return ok, message


def make_pc_executor(deps: PcDeps) -> Executor:
    async def execute(action: PendingAction) -> str:
        # Only reachable through Gate.confirm (PENDING -> EXECUTING).
        args = dict(action.args)
        if allow := args.pop(ALLOW, None):
            allowed = await deps.link.call("allow_app", allow)
            if not allowed.get("ok"):
                raise GateFailure(explain(allowed, deps.polite))
        if action.tool == TASK:
            return await _begin(deps, PcApp(args["id"], args["app"], ()), args["goal"])
        ok, message = await _perform(deps, action.tool, args)
        if not ok:
            raise GateFailure(message)
        return message

    return execute


async def _begin(deps: PcDeps, app: PcApp, goal: str) -> str:
    if deps.tasks.running:
        await deps.tasks.stop()
    deps.tasks.start(app, goal)
    return STARTED


async def _stop_task(deps: PcDeps) -> str:
    await deps.events.tool_call("pc_stop_task", "running")
    stopped = await (deps.stop_all or deps.tasks.stop)()
    await deps.events.tool_call("pc_stop_task", "done")
    return deps.polite(STOPPED if stopped else NO_TASK)


async def _start_task(deps: PcDeps, args: dict) -> str:
    """Never waits for the task itself."""
    heard = _text(args, "app", "ยังไม่รู้ว่าแอปไหน ให้ถามผู้ใช้")
    goal = _text(args, "goal", "ยังไม่รู้ว่าให้ทำอะไร ให้ถามผู้ใช้")
    if len(goal) > MAX_GOAL:
        raise ToolError(f"goal ยาวเกิน {MAX_GOAL} ตัวอักษร สรุปให้สั้นลง")
    try:
        found = await deps.link.call("find_app", {"app": heard, "use": "task"})
    except McpUnavailable as exc:
        raise ToolError(deps.polite(MESSAGES["offline"])) from exc
    new = found.get("code") == "needs_ok"
    if not new and not found.get("ok"):
        raise ToolError(explain(found, deps.polite))
    if deps.tasks.running and not args.get("replace"):
        return f'มีงาน "{deps.tasks.goal}" ทำอยู่ ถามผู้ใช้ว่าจะหยุดแล้วเริ่มงานใหม่ไหม'
    app = PcApp(found["id"], found["app"], ())
    if not new and not deps.taint.active:
        return await _begin(deps, app, goal)
    action = deps.gate.propose(
        server="pc", tool=TASK,
        args={"app": app.name, "id": app.id, "goal": goal, **({ALLOW: {"id": app.id, "use": "task"}} if new else {})},
        summary_th=f"ให้ Nano ทำงานในแอป {app.name}", details={"app": app.name, "goal": goal})
    await deps.events.confirm(action)
    return (f"รอการยืนยัน (action_id={action.id}): {action.summary_th} "
            "ทวนสิ่งที่จะทำให้ผู้ใช้สั้นๆ แล้วถามว่าอนุญาตไหม")


def _task_schema() -> dict:
    return {
        "name": TASK,
        "description": TASK_DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {
                "app": {"type": "string"},
                "goal": {"type": "string", "description": "สิ่งที่ต้องได้เมื่อเสร็จ ครบทุกอย่างที่ผู้ใช้บอก"},
                "replace": {"type": "boolean", "description": "หยุดงานที่ทำอยู่ก่อน ใช้เมื่อผู้ใช้ตกลงแล้วเท่านั้น"},
            },
            "required": ["app", "goal"],
        },
    }


def _schema(apps: list[PcApp], *, tasks: bool) -> dict:
    lines = [DESCRIPTION, *([STOP_DESCRIPTION] if tasks else [])]
    if apps:
        lines.append("คำเรียกภาษาไทย: " + ", ".join(f"{a.id} ({a.thai[0] if a.thai else a.name})" for a in apps))
    lines.append("แอปอื่นที่ติดตั้งในเครื่องก็ใช้ได้ ใส่ชื่อภาษาอังกฤษตามที่ Windows แสดง เช่น Notepad, Calculator "
                 "ถ้าไม่พบให้บอกผู้ใช้ตรงๆ ห้ามเปิดแอปอื่นแทน")
    return {
        "name": "pc_quick",
        "description": "\n".join(lines),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": [
                    "open_app", "media", "volume", "type_text", *(["stop_task"] if tasks else [])]},
                # not an enum: forced to choose, a model opens VS Code when asked for Notepad
                "app": {"type": "string", "description": "แอปที่ผู้ใช้บอก ชื่อในรายการข้างบน หรือชื่อภาษาอังกฤษของแอปอื่น"},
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
        if raw_arguments.get("action") == "stop_task" and deps.tasks:
            return await _stop_task(deps)
        tool, args = _to_call(raw_arguments)
        if tool == "type_text" and deps.taint.active:
            app = names.get(args["app"], args["app"])
            action = deps.gate.propose(
                server="pc", tool=tool, args=args, summary_th=f"พิมพ์ข้อความใน {app}",
                details={"app": app, "text": args["text"]})
            await deps.events.confirm(action)
            return (f"รอการยืนยัน (action_id={action.id}): {action.summary_th} "
                    "ทวนข้อความให้ผู้ใช้สั้นๆ แล้วถามว่ายืนยันไหม")
        if "app" in args and args["app"] not in names:
            question = await ask_to_allow(deps, args["app"], "open", tool=tool, args=args, summary="ให้ Nano ใช้แอป {app}")
            if question:
                return question
        async with ctx.with_filler(deps.polite(FILLER), delay=FILLER_DELAY_S):
            return (await _perform(deps, tool, args))[1]

    async def pc_task(raw_arguments: dict, ctx: RunContext) -> str:
        return await _start_task(deps, raw_arguments)

    tools = [function_tool(pc_quick, raw_schema=_schema(deps.link.apps, tasks=deps.tasks is not None))]
    if deps.tasks:
        tools.append(function_tool(pc_task, raw_schema=_task_schema()))
    return tools

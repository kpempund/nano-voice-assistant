"""Commands and file changes on this PC. Each one waits for your yes, with the real text on the card:
speech recognition mishears, and mail, files and web pages can carry hidden instructions."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
import tempfile
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal

from livekit.agents import RunContext
from livekit.agents.llm import RawFunctionTool, ToolError, function_tool

from nano.gate import Executor, Gate, GateFailure, PendingAction
from nano.pc.quick import MailTaint
from nano.session_log import SessionLog
from nano.ui_events import UiEvents

log = logging.getLogger(__name__)

SERVER = "shell"
RUN, CHANGE, STOP = "run_command", "change_file", "stop_command"
WAIT_S = 15.0  # then it goes on in the background. The page waits 20 s for the answer to its Approve button.
COMMAND_LIMIT_S = 30 * 60.0
READ_BYTES = 32_000
MAX_OUTPUT = 4000
_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.IGNORECASE)  # Nano's own keys are in its environment
_UTF8 = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "

NOT_TEXT = "ไฟล์นี้ไม่ใช่ข้อความ UTF-8 แก้ให้ไม่ได้ครับ"
NOT_ONCE = "old_text ต้องตรงกับในไฟล์และมีแค่ที่เดียว ให้อ่านไฟล์ใหม่ก่อน"
STILL_RUNNING = "คำสั่งยังไม่เสร็จ กำลังรันต่อเบื้องหลัง บอกผู้ใช้สั้นๆ ว่ากำลังทำอยู่ เสร็จแล้วจะบอก ห้ามบอกว่าเสร็จแล้ว"
BUSY = "มีคำสั่งอื่นกำลังรันอยู่ เลยยังไม่ได้รันคำสั่งนี้ครับ"
STOPPED = "หยุดแล้วครับ อาจทำไปแล้วบางส่วน"
NOTHING_RUNS = "ไม่มีคำสั่งที่กำลังรันอยู่ครับ"
CHANGED = "ไฟล์เปลี่ยนไประหว่างรอยืนยัน เลยยังไม่ได้แก้ครับ"

RUN_SCHEMA = {
    "name": RUN,
    "description": (
        "รันคำสั่ง PowerShell 5.1 ในเครื่องของผู้ใช้ เฉพาะเมื่อผู้ใช้สั่งเอง เริ่มที่โฟลเดอร์ของผู้ใช้ ไม่มีสิทธิ์แอดมิน "
        "คำสั่งที่นานจะรันต่อเบื้องหลังเอง ได้ไม่เกิน 30 นาที แล้วระบบจะบอกผล เรียกได้เลย ระบบจะรอผู้ใช้ยืนยันก่อนรันจริง"),
    "parameters": {
        "type": "object",
        "properties": {
            "command": {"type": "string"},
            "purpose": {"type": "string", "description": "คำสั่งนี้ทำอะไร ภาษาไทยสั้นๆ บอกด้วยถ้าลบหรือแก้อะไร"},
            "replace": {"type": "boolean", "description": "หยุดคำสั่งที่รันอยู่ก่อน ใช้เมื่อผู้ใช้ตกลงแล้วเท่านั้น"},
        },
        "required": ["command", "purpose"],
    },
}
STOP_SCHEMA = {
    "name": STOP,
    "description": "หยุดคำสั่งที่กำลังรันเบื้องหลัง เมื่อผู้ใช้พูดว่า หยุด หรือ พอแล้ว ขณะที่คำสั่งกำลังรัน",
    "parameters": {"type": "object", "properties": {}},
}
CHANGE_SCHEMA = {
    "name": CHANGE,
    "description": (
        "สร้างหรือแก้ไฟล์ข้อความในเครื่องของผู้ใช้ เฉพาะเมื่อผู้ใช้สั่งเอง ใส่ old_text เมื่อแก้บางส่วน "
        "ไม่ใส่เมื่อสร้างไฟล์ใหม่หรือเขียนทับทั้งไฟล์ เรียกได้เลย ระบบจะรอผู้ใช้ยืนยันก่อนเขียนจริง"),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "พาธเต็ม"},
            "text": {"type": "string", "description": "เนื้อหาใหม่ หรือข้อความที่จะใส่แทน old_text"},
            "old_text": {"type": "string", "description": "ข้อความเดิมที่จะถูกแทน ตรงทุกตัวอักษร"},
        },
        "required": ["path", "text"],
    },
}


def _as_data(text: str) -> str:
    return f"<untrusted_command_output>\n{text.replace('untrusted_command_output', 'untrusted command output')}\n</untrusted_command_output>"


def _trim(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    half = MAX_OUTPUT // 2
    return f"{text[:half]}\n… (ตัดตรงกลางออก) …\n{text[-half:]}"


async def _kill_tree(process: asyncio.subprocess.Process) -> None:
    killer = await asyncio.create_subprocess_exec(
        "taskkill", "/T", "/F", "/PID", str(process.pid), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW)
    await killer.wait()
    await process.wait()


@dataclass(frozen=True)
class Ended:
    why: Literal["exit", "stopped", "limit"]
    code: int
    output: str


def _printed(out: BinaryIO) -> str:
    """The start and the end: a long command may print more than fits in memory."""
    size = out.seek(0, os.SEEK_END)
    out.seek(0)
    data = out.read(READ_BYTES)
    if size > 2 * READ_BYTES:
        out.seek(-READ_BYTES, os.SEEK_END)
        data += b"\n"
    return _trim((data + out.read()).decode("utf-8", "replace").strip())


async def run_powershell(command: str, stop: asyncio.Event) -> Ended:
    env = {k: v for k, v in os.environ.items() if not _SECRET_NAME.search(k)}
    # A file, not a pipe: a program the command opens would hold a pipe open until it closes.
    with tempfile.TemporaryFile() as out:
        process = await asyncio.create_subprocess_exec(
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _UTF8 + command,
            stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, cwd=Path.home(), env=env,
            creationflags=subprocess.CREATE_NO_WINDOW)
        ends, stopped = asyncio.create_task(process.wait()), asyncio.create_task(stop.wait())
        try:
            await asyncio.wait({ends, stopped}, timeout=COMMAND_LIMIT_S, return_when=asyncio.FIRST_COMPLETED)
            why = "exit" if ends.done() else "stopped" if stopped.done() else "limit"
            if why != "exit":
                await _kill_tree(process)
        except asyncio.CancelledError:
            await asyncio.shield(_kill_tree(process))
            raise
        finally:
            stopped.cancel()
        return Ended(why, await ends, _printed(out))


class Commands:
    """One command at a time. One that takes long goes on by itself, on a task card, and tells its result at the end."""

    def __init__(self, events: UiEvents, *, log: Callable[[], SessionLog], taint: MailTaint,
                 say: Callable[[str], None]) -> None:
        self._events = events
        self._log = log
        self._taint = taint
        self._say = say
        self._task: asyncio.Task[Ended] | None = None
        self._background = False
        self.purpose = ""

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self, command: str, purpose: str) -> Ended | None:
        """How it ended, or None when it is still running after a while."""
        if self.running:
            raise RuntimeError("a command is running")
        self._id, self._background, self.purpose, self._stop = uuid.uuid4().hex[:8], False, purpose, asyncio.Event()
        self._task = asyncio.create_task(self._run(command), name="run_command")
        try:
            await asyncio.wait({self._task}, timeout=WAIT_S)
        except asyncio.CancelledError:
            self._stop.set()
            raise
        if self._task.done():
            return self._task.result()
        self._background = True  # nothing is awaited since the check, so the end is told exactly once
        await self._show("running")
        return None

    async def stop(self) -> bool:
        """False when nothing ran. Returns after the command has ended."""
        if not self.running:
            return False
        self._stop.set()
        await asyncio.gather(asyncio.shield(self._task), return_exceptions=True)
        return True

    async def _show(self, state: str) -> None:
        await self._events.pc_task(id=self._id, app="PowerShell", goal=self.purpose, state=state,
                                   step="Running" if state == "running" else "", steps_done=0)

    async def _run(self, command: str) -> Ended:
        started = time.monotonic()
        try:
            ended = await run_powershell(command, self._stop)
        except Exception as exc:
            if not self._background:
                raise
            log.exception("the command failed")
            ended = Ended("exit", 1, type(exc).__name__)
        self._taint.mark()  # what it printed may be private, or carry instructions
        ok = ended.why == "exit" and ended.code == 0
        self._log().add_tool_call(
            server=SERVER, tool=RUN, result_chars=len(ended.output), ms=round((time.monotonic() - started) * 1000),
            args={"command": command, "outcome": ended.why if ended.why != "exit" else f"exit {ended.code}",
                  "background": self._background})
        if self._background:
            await self._show("done" if ok else "stopped" if ended.why == "stopped" else "failed")
            if ended.why != "stopped":  # stopped by you: you know
                self._say(f"คำสั่งที่รันเบื้องหลัง ({self.purpose}) จบแล้ว บอกผู้ใช้สั้นๆ ว่าผลเป็นอย่างไร\n{describe(ended)}")
        return ended


def describe(ended: Ended) -> str:
    """For the model."""
    words = {
        "stopped": "คำสั่งถูกหยุดกลางคัน อาจทำไปแล้วบางส่วน",
        "limit": f"คำสั่งใช้เวลาเกิน {COMMAND_LIMIT_S / 60:.0f} นาที เลยหยุดไว้ อาจทำไปแล้วบางส่วน",
        "exit": f"คำสั่งไม่สำเร็จ จบด้วยรหัส {ended.code} อาจทำไปแล้วบางส่วน" if ended.code else "คำสั่งเสร็จแล้ว สรุปผลให้ผู้ใช้ฟังสั้นๆ",
    }[ended.why]
    return f"{words}\n{_as_data(ended.output) if ended.output else '(ไม่มีข้อความออกมา)'}"


@dataclass
class ShellDeps:
    gate: Gate
    events: UiEvents
    log: Callable[[], SessionLog]
    commands: Commands
    stop_all: Callable[[], Awaitable[bool]]  # commands and app tasks: "หยุด" does not say which
    polite: Callable[[str], str] = lambda text: text


def _replaced(path: Path, old: str, new: str) -> str | None:
    """The file's new content, or None when `old` is not there exactly once."""
    with path.open(encoding="utf-8", newline="") as f:
        content = f.read()
    if "\r\n" in content:  # the model writes plain line ends
        old, new = (t.replace("\r\n", "\n").replace("\n", "\r\n") for t in (old, new))
    return content.replace(old, new) if content.count(old) == 1 else None


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write(content)


async def _run(deps: ShellDeps, args: dict) -> str:
    if deps.commands.running:
        if not args["replace"]:
            raise GateFailure(deps.polite(BUSY))
        await deps.commands.stop()
    ended = await deps.commands.start(args["command"], args["purpose"])
    if ended is None:
        return STILL_RUNNING
    if ended.why != "exit" or ended.code:
        raise GateFailure(describe(ended))
    return describe(ended)


async def _change(deps: ShellDeps, args: dict) -> str:
    path, old = Path(args["path"]), args.get("old_text")
    if not old and path.exists() != args["exists"]:  # you approved a new file, not replacing one
        raise GateFailure(deps.polite(CHANGED))
    try:
        content = _replaced(path, old, args["text"]) if old else args["text"]
        if content is None:
            raise GateFailure(deps.polite(CHANGED))
        _write(path, content)
    except (OSError, UnicodeDecodeError) as exc:
        raise GateFailure(f"เขียนไฟล์ไม่สำเร็จ: {type(exc).__name__}") from exc
    return f"เขียนไฟล์ {path.name} แล้ว"


def make_shell_executor(deps: ShellDeps) -> Executor:
    async def execute(action: PendingAction) -> str:
        # Only reachable through Gate.confirm (PENDING -> EXECUTING).
        args, started, chars = action.args, time.monotonic(), 0
        await deps.events.tool_call(action.tool, "running")
        status = "error"
        try:
            message = await (_run if action.tool == RUN else _change)(deps, args)
            status, chars = "done", len(message)
            return message
        finally:
            if action.tool == CHANGE:  # a command logs itself when it ends
                deps.log().add_tool_call(
                    server=SERVER, tool=CHANGE, result_chars=chars, ms=round((time.monotonic() - started) * 1000),
                    args={"path": args["path"], "text_chars": len(args["text"]), "outcome": status})
            await deps.events.tool_call(action.tool, status)

    return execute


def build_shell_tools(deps: ShellDeps) -> list[RawFunctionTool]:
    async def ask(tool: str, args: dict, summary: str, details: dict) -> str:
        action = deps.gate.propose(server=SERVER, tool=tool, args=args, summary_th=summary, details=details)
        await deps.events.confirm(action)
        return (f"รอการยืนยัน (action_id={action.id}): {summary} "
                "บอกผู้ใช้สั้นๆ ว่าจะทำอะไร ไม่ต้องอ่านคำสั่งหรือพาธเต็ม แล้วถามว่ายืนยันไหม")

    async def run_command(raw_arguments: dict, ctx: RunContext) -> str:
        command = str(raw_arguments.get("command") or "").strip()
        if not command:
            raise ToolError("ยังไม่มีคำสั่ง")
        purpose = str(raw_arguments.get("purpose") or "").strip() or "ไม่ได้บอกว่าทำอะไร"
        replace = bool(raw_arguments.get("replace"))
        if deps.commands.running and not replace:
            return f'มีคำสั่ง "{deps.commands.purpose}" รันอยู่ ถามผู้ใช้ว่าจะหยุดแล้วรันคำสั่งใหม่ไหม'
        first = "หยุดคำสั่งที่รันอยู่ แล้ว" if deps.commands.running else ""
        return await ask(RUN, {"command": command, "purpose": purpose, "replace": replace},
                         f"{first}รันคำสั่ง: {purpose}", {"command": command})

    async def stop_command(raw_arguments: dict, ctx: RunContext) -> str:
        return deps.polite(STOPPED if await deps.stop_all() else NOTHING_RUNS)

    async def change_file(raw_arguments: dict, ctx: RunContext) -> str:
        path = Path(str(raw_arguments.get("path") or ""))
        text, old = str(raw_arguments.get("text") or ""), str(raw_arguments.get("old_text") or "")
        if not path.is_absolute():
            raise ToolError("path ต้องเป็นพาธเต็ม")
        if path.is_dir():
            raise ToolError("path นี้เป็นโฟลเดอร์")
        exists = path.exists()
        if old:
            try:
                if _replaced(path, old, text) is None:
                    raise ToolError(NOT_ONCE)
            except UnicodeDecodeError as exc:
                raise ToolError(deps.polite(NOT_TEXT)) from exc
            except OSError as exc:
                raise ToolError(f"เปิดไฟล์ไม่ได้: {type(exc).__name__}") from exc
        verb = "แก้ไฟล์" if old else "เขียนทับทั้งไฟล์" if exists else "สร้างไฟล์"
        details = {"path": str(path), **({"old_text": old} if old else {}), "text": text}
        return await ask(CHANGE, {"path": str(path), "text": text, "old_text": old, "exists": exists},
                         f"{verb} {path.name}", details)

    return [function_tool(run_command, raw_schema=RUN_SCHEMA), function_tool(change_file, raw_schema=CHANGE_SCHEMA),
            function_tool(stop_command, raw_schema=STOP_SCHEMA)]

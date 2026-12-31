"""Commands and file changes on this PC. Each one waits for your yes, with the real text on the card:
speech recognition mishears, and mail, files and web pages can carry hidden instructions."""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from livekit.agents import RunContext
from livekit.agents.llm import RawFunctionTool, ToolError, function_tool

from nano.gate import Executor, Gate, GateFailure, PendingAction
from nano.pc.quick import MailTaint
from nano.session_log import SessionLog
from nano.ui_events import UiEvents

SERVER = "shell"
RUN, CHANGE = "run_command", "change_file"
COMMAND_TIMEOUT_S = 60.0
MAX_OUTPUT = 4000
_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.IGNORECASE)  # Nano's own keys are in its environment
_UTF8 = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "

NOT_TEXT = "ไฟล์นี้ไม่ใช่ข้อความ UTF-8 แก้ให้ไม่ได้ครับ"
NOT_ONCE = "old_text ต้องตรงกับในไฟล์และมีแค่ที่เดียว ให้อ่านไฟล์ใหม่ก่อน"
CHANGED = "ไฟล์เปลี่ยนไประหว่างรอยืนยัน เลยยังไม่ได้แก้ครับ"

RUN_SCHEMA = {
    "name": RUN,
    "description": (
        "รันคำสั่ง PowerShell 5.1 ในเครื่องของผู้ใช้ เฉพาะเมื่อผู้ใช้สั่งเอง เริ่มที่โฟลเดอร์ของผู้ใช้ ไม่มีสิทธิ์แอดมิน "
        "และต้องจบใน 60 วินาที เรียกได้เลย ระบบจะรอผู้ใช้ยืนยันก่อนรันจริง"),
    "parameters": {
        "type": "object",
        "properties": {
            "command": {"type": "string"},
            "purpose": {"type": "string", "description": "คำสั่งนี้ทำอะไร ภาษาไทยสั้นๆ บอกด้วยถ้าลบหรือแก้อะไร"},
        },
        "required": ["command", "purpose"],
    },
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


@dataclass
class ShellDeps:
    gate: Gate
    events: UiEvents
    log: Callable[[], SessionLog]
    taint: MailTaint
    polite: Callable[[str], str] = lambda text: text


def _as_data(text: str) -> str:
    return f"<untrusted_command_output>\n{text.replace('untrusted_command_output', 'untrusted command output')}\n</untrusted_command_output>"


def _trim(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    half = MAX_OUTPUT // 2
    return f"{text[:half]}\n… (ตัดออก {len(text) - MAX_OUTPUT} ตัวอักษร) …\n{text[-half:]}"


async def _kill_tree(process: asyncio.subprocess.Process) -> None:
    killer = await asyncio.create_subprocess_exec(
        "taskkill", "/T", "/F", "/PID", str(process.pid), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW)
    await killer.wait()
    await process.wait()


async def run_powershell(command: str) -> tuple[int | None, str]:
    """The exit code (None: stopped after the time limit) and what it printed."""
    env = {k: v for k, v in os.environ.items() if not _SECRET_NAME.search(k)}
    # A file, not a pipe: a program the command opens would hold a pipe open until it closes.
    with tempfile.TemporaryFile() as out:
        process = await asyncio.create_subprocess_exec(
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _UTF8 + command,
            stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, cwd=Path.home(), env=env,
            creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            code = await asyncio.wait_for(process.wait(), COMMAND_TIMEOUT_S)
        except TimeoutError:
            await _kill_tree(process)
            code = None
        except asyncio.CancelledError:
            await asyncio.shield(_kill_tree(process))
            raise
        out.seek(0)
        return code, _trim(out.read().decode("utf-8", "replace").strip())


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
    code, output = await run_powershell(args["command"])
    deps.taint.mark()
    shown = _as_data(output) if output else "(ไม่มีข้อความออกมา)"
    if code is None:
        raise GateFailure(f"คำสั่งใช้เวลาเกิน 60 วินาที เลยหยุดไว้ อาจทำไปแล้วบางส่วน\n{shown}")
    if code:
        raise GateFailure(f"คำสั่งจบด้วยรหัส {code} อาจทำไปแล้วบางส่วน\n{shown}")
    return f"ผลของคำสั่ง สรุปให้ผู้ใช้ฟังสั้นๆ\n{shown}"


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
            shown = {"command": args["command"]} if action.tool == RUN else {
                "path": args["path"], "text_chars": len(args["text"])}
            deps.log().add_tool_call(server=SERVER, tool=action.tool, args={**shown, "outcome": status},
                                     result_chars=chars, ms=round((time.monotonic() - started) * 1000))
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
        return await ask(RUN, {"command": command}, f"รันคำสั่ง: {purpose}", {"command": command})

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

    return [function_tool(run_command, raw_schema=RUN_SCHEMA), function_tool(change_file, raw_schema=CHANGE_SCHEMA)]

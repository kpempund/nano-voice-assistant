import asyncio
import json
import sys
import time
from types import SimpleNamespace

import pytest
from livekit.agents.llm import ToolError

from nano.gate import Gate
from nano.pc import shell
from nano.pc.quick import MailTaint
from nano.pc.shell import Commands, ShellDeps, build_shell_tools, make_shell_executor
from nano.session_log import SessionLog
from nano.ui_events import UiEvents

windows = pytest.mark.skipif(sys.platform != "win32", reason="runs PowerShell")


@pytest.fixture
def env(tmp_path):
    sent = []

    async def sink(text):
        sent.append(json.loads(text))

    log = SessionLog(tmp_path / "log", config={})
    events, taint, told = UiEvents(sink), MailTaint(), []
    commands = Commands(events, log=lambda: log, taint=taint, say=told.append)
    deps = ShellDeps(gate=None, events=events, log=lambda: log, commands=commands, stop_all=commands.stop)
    deps.gate = Gate(make_shell_executor(deps))
    run, change, stop = build_shell_tools(deps)

    async def yes():
        deps.gate.note_user_turn()
        return await deps.gate.confirm(deps.gate.current.id, decided_by="voice")

    return SimpleNamespace(
        run=lambda **a: run(raw_arguments=a, ctx=None), change=lambda **a: change(raw_arguments=a, ctx=None),
        stop=lambda: stop(raw_arguments={}, ctx=None), yes=yes, gate=deps.gate, taint=taint, sent=sent, log=log,
        commands=commands, told=told)


@windows
async def test_a_command_waits_for_a_yes_and_shows_itself(env, tmp_path):
    made = tmp_path / "ไฟล์ใหม่.txt"
    command = f"New-Item '{made}' | Out-Null; 'สวัสดี \"x\"'"
    out = await env.run(command=command, purpose="สร้างไฟล์")
    assert out.startswith("รอการยืนยัน (action_id=") and not made.exists()
    [card] = [e["action"] for e in env.sent if e["type"] == "confirm"]
    assert card["details"] == {"command": command}
    denied = await env.gate.confirm(env.gate.current.id, decided_by="voice")  # the model may not say yes itself
    assert not denied.ok and not made.exists()
    outcome = await env.yes()
    assert outcome.ok and made.exists() and 'สวัสดี "x"' in outcome.action.result
    assert env.taint.private  # what it printed may be private, or carry instructions
    assert env.log._data["turns"][-1]["tool_calls"][0]["args"] == {
        "command": command, "outcome": "exit 0", "background": False}
    assert env.told == [] and not any(e["type"] == "pc_task" for e in env.sent)


@windows
async def test_a_failed_command_says_what_it_printed(env):
    await env.run(command="Write-Output before; exit 3", purpose="x")
    outcome = await env.yes()
    assert not outcome.ok and "รหัส 3" in outcome.message_th and "before" in outcome.message_th


@windows
async def test_a_command_cannot_see_nanos_keys(monkeypatch):
    monkeypatch.setenv("PAXA_API_KEY", "hidden")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "hidden")
    ended = await shell.run_powershell("\"[$env:PAXA_API_KEY$env:CLAUDE_CODE_OAUTH_TOKEN]\"", asyncio.Event())
    assert (ended.code, ended.output) == (0, "[]")


@windows
async def test_a_command_that_never_ends_is_stopped(monkeypatch):
    monkeypatch.setattr(shell, "COMMAND_LIMIT_S", 2.0)
    started = time.monotonic()
    ended = await shell.run_powershell("ping -n 60 127.0.0.1", asyncio.Event())
    assert ended.why == "limit" and time.monotonic() - started < 15


@windows
async def test_a_program_it_opens_does_not_hold_it():
    started = time.monotonic()
    ended = await shell.run_powershell(
        "Start-Process ping -ArgumentList '-n','8','127.0.0.1' -WindowStyle Hidden", asyncio.Event())
    assert ended.code == 0 and time.monotonic() - started < 6


def cards(env):
    return [(e["app"], e["goal"], e["state"]) for e in env.sent if e["type"] == "pc_task"]


@windows
async def test_a_long_command_goes_on_and_tells_its_result(env, monkeypatch):
    monkeypatch.setattr(shell, "WAIT_S", 0.3)
    await env.run(command="Start-Sleep 3; 'finished'", purpose="งานยาว")
    outcome = await env.yes()
    assert outcome.ok and outcome.action.result == shell.STILL_RUNNING
    assert cards(env) == [("PowerShell", "งานยาว", "running")] and env.told == []
    env.taint.clear()
    assert (await env.commands._task).code == 0
    assert cards(env)[-1][2] == "done"
    [said] = env.told
    assert "finished" in said and "<untrusted_command_output>" in said and env.taint.private
    assert env.log._data["turns"][-1]["tool_calls"][0]["args"]["background"] is True


@windows
async def test_a_long_command_that_fails_is_told_as_failed(env, monkeypatch):
    monkeypatch.setattr(shell, "WAIT_S", 0.3)
    await env.run(command="Start-Sleep 2; exit 4", purpose="งานยาว")
    await env.yes()
    await env.commands._task
    assert "รหัส 4" in env.told[0] and cards(env)[-1][2] == "failed"


@windows
async def test_stop_ends_the_command_and_what_it_started(env, monkeypatch, tmp_path):
    monkeypatch.setattr(shell, "WAIT_S", 1.0)
    late = tmp_path / "late"
    inner = f"Start-Sleep 4; New-Item '{late}'"
    await env.run(command=f"powershell -NoProfile -Command \"{inner}\"", purpose="งานยาว")
    await env.yes()
    assert await env.stop() == shell.STOPPED and not env.commands.running
    assert cards(env)[-1][2] == "stopped" and env.told == []
    await asyncio.sleep(5)
    assert not late.exists()
    assert await env.stop() == shell.NOTHING_RUNS


@windows
async def test_a_second_command_asks_before_it_replaces_the_first(env, monkeypatch):
    monkeypatch.setattr(shell, "WAIT_S", 1.0)
    await env.run(command="Start-Sleep 60", purpose="งานแรก")
    await env.yes()
    assert "งานแรก" in await env.run(command="'two'", purpose="งานสอง") and env.gate.current is None
    assert "หยุดคำสั่งที่รันอยู่" in await env.run(command="'two'", purpose="งานสอง", replace=True)
    assert env.commands.running  # not before the yes
    monkeypatch.setattr(shell, "WAIT_S", 15.0)
    outcome = await env.yes()
    assert outcome.ok and "two" in outcome.action.result and env.told == []


@windows
async def test_much_output_is_cut_in_the_middle():
    ended = await shell.run_powershell("'first'; 'x' * 200000; 'last'", asyncio.Event())
    assert ended.output.startswith("first") and ended.output.endswith("last") and len(ended.output) < 5000


async def test_a_new_file_and_then_a_change(env, tmp_path):
    path = tmp_path / "new" / "note.txt"
    assert "สร้างไฟล์ note.txt" in await env.change(path=str(path), text="หนึ่ง\nสอง\n")
    assert not path.exists()
    assert (await env.yes()).ok and path.read_text(encoding="utf-8") == "หนึ่ง\nสอง\n"
    assert "แก้ไฟล์" in await env.change(path=str(path), old_text="สอง", text="สาม")
    assert (await env.yes()).ok and path.read_text(encoding="utf-8") == "หนึ่ง\nสาม\n"
    assert "เขียนทับทั้งไฟล์" in await env.change(path=str(path), text="x")


async def test_windows_line_ends_stay(env, tmp_path):
    path = tmp_path / "a.txt"
    path.write_bytes(b"a\r\nb\r\nc\r\n")
    await env.change(path=str(path), old_text="a\nb", text="x\ny")
    assert (await env.yes()).ok and path.read_bytes() == b"x\r\ny\r\nc\r\n"


async def test_a_file_that_changed_while_waiting_is_left_alone(env, tmp_path):
    path = tmp_path / "a.txt"
    await env.change(path=str(path), text="mine")
    path.write_text("theirs")
    assert not (await env.yes()).ok and path.read_text() == "theirs"
    await env.change(path=str(path), old_text="theirs", text="mine")
    path.write_text("other")
    assert not (await env.yes()).ok and path.read_text() == "other"


@pytest.mark.parametrize("args", [
    {"path": "a.txt", "text": "x"}, {"path": "", "text": "x"}, {"path": "{tmp}", "text": "x"},
    {"path": "{tmp}/a.txt", "text": "x", "old_text": "a"}, {"path": "{tmp}/b.bin", "text": "x", "old_text": "a"},
    {"path": "{tmp}/none.txt", "text": "x", "old_text": "a"}])
async def test_an_impossible_change_is_not_offered(env, tmp_path, args):
    (tmp_path / "a.txt").write_text("a a")
    (tmp_path / "b.bin").write_bytes(b"a\xff\xfe")
    with pytest.raises(ToolError):
        await env.change(**{**args, "path": args["path"].replace("{tmp}", str(tmp_path))})
    assert env.gate.current is None

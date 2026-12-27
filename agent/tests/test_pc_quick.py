import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from livekit.agents.llm import ToolError
from livekit.agents.llm.tool_context import get_raw_function_info

from nano.gate import Gate
from nano.mcp.client import McpUncertain, McpUnavailable
from nano.pc.link import PcApp
from nano.pc.quick import MailTaint, PcDeps, build_pc_tools, make_pc_executor
from nano.session_log import SessionLog
from nano.speech_style import polite
from nano.tools import route_executors
from nano.ui_events import UiEvents

APPS = [PcApp("vscode", "VS Code", ("วีเอสโค้ด",)), PcApp("chrome", "Chrome", ("โครม",))]


class FakeLink:
    def __init__(self, apps=APPS):
        self.apps = apps
        self.calls = []
        self.answer = {"ok": True, "code": "ok"}
        self.needs_ok = None  # an app you have not allowed yet: its id

    async def call(self, tool, args):
        self.calls.append((tool, args))
        if tool == "allow_app":
            self.needs_ok = None
            return {"ok": True, "code": "ok"}
        if self.needs_ok:
            return {"ok": False, "code": "needs_ok", "app": "Notepad", "id": self.needs_ok}
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Ctx:
    @asynccontextmanager
    async def with_filler(self, source, *, delay=0):
        yield


@pytest.fixture
def env(tmp_path):
    sent = []

    async def sink(text):
        sent.append(json.loads(text))

    async def google(action):
        return f"google did {action.tool}"

    log = SessionLog(tmp_path, config={})
    log.start_turn("hi")
    deps = PcDeps(link=FakeLink(), gate=None, events=UiEvents(sink), log=lambda: log,
                  taint=MailTaint(), since_release=lambda: 1234)
    deps.gate = Gate(route_executors({"google": google, "pc": make_pc_executor(deps)}))
    [tool] = build_pc_tools(deps)
    return SimpleNamespace(deps=deps, tool=tool, link=deps.link, gate=deps.gate, taint=deps.taint, log=log, sent=sent)


async def run(env, **args):
    return await env.tool(raw_arguments=args, ctx=Ctx())


@pytest.mark.parametrize("args,call", [
    ({"action": "media", "command": "pause"}, ("media", {"command": "pause"})),
    ({"action": "volume", "command": "set", "level": 30}, ("volume", {"command": "set", "level": 30})),
    ({"action": "volume", "command": "set", "level": "30"}, ("volume", {"command": "set", "level": 30})),
    ({"action": "volume", "command": "up", "level": 10}, ("volume", {"command": "up"})),
    ({"action": "open_app", "app": "vscode", "command": None}, ("open_app", {"app": "vscode"})),
    ({"action": "type_text", "app": "vscode", "text": "สวัสดี"}, ("type_text", {"app": "vscode", "text": "สวัสดี"})),
])
async def test_forwards_a_valid_call(env, args, call):
    out = await run(env, **args)
    assert env.link.calls == [call]
    assert out.startswith("ทำแล้ว")


@pytest.mark.parametrize("args", [
    {"action": "media", "command": "up"}, {"action": "volume", "command": "pause"},
    {"action": "volume", "command": "set"}, {"action": "volume", "command": "set", "level": 101},
    {"action": "volume", "command": "set", "level": "ดัง"},
    {"action": "open_app"}, {"action": "open_app", "app": " "},
    {"action": "type_text", "text": "x"}, {"action": "type_text", "app": "vscode"},
    {"action": "shell"}, {}])
async def test_an_invalid_call_is_not_sent(env, args):
    with pytest.raises(ToolError):
        await run(env, **args)
    assert env.link.calls == []


async def test_after_reading_mail_typing_waits_for_a_confirmation(env):
    env.taint.mark()
    out = await run(env, action="type_text", app="vscode", text="สวัสดี")
    assert out.startswith("รอการยืนยัน (action_id=")
    assert env.link.calls == []
    confirm = next(e for e in env.sent if e["type"] == "confirm")["action"]
    assert confirm["details"] == {"app": "VS Code", "text": "สวัสดี"}
    env.gate.note_user_turn()
    outcome = await env.gate.confirm(env.gate.current.id, decided_by="voice")
    assert outcome.ok
    assert env.link.calls == [("type_text", {"app": "vscode", "text": "สวัสดี"})]


@pytest.mark.parametrize("answer,says", [
    ({"ok": False, "code": "no_text_field", "app": "VS Code"}, "ไม่เห็นช่องพิมพ์"),
    (McpUncertain("lost"), "ห้ามทำซ้ำเอง"),
])
async def test_a_confirmed_action_that_fails_says_why(env, answer, says):
    env.taint.mark()
    await run(env, action="type_text", app="vscode", text="ก")
    env.link.answer = answer
    env.gate.note_user_turn()
    outcome = await env.gate.confirm(env.gate.current.id, decided_by="voice")
    assert not outcome.ok and says in outcome.message_th


@pytest.mark.parametrize("args", [
    {"action": "media", "command": "pause"}, {"action": "volume", "command": "up"}, {"action": "open_app", "app": "vscode"}])
async def test_reading_mail_does_not_hold_back_the_rest(env, args):
    env.taint.mark()
    await run(env, **args)
    assert len(env.link.calls) == 1


async def test_the_next_user_turn_clears_it(env):
    env.taint.mark()
    env.taint.clear()
    await run(env, action="type_text", app="vscode", text="ก")
    assert len(env.link.calls) == 1


async def test_a_google_confirmation_still_reaches_google(env):
    action = env.gate.propose(server="google", tool="send_gmail_message", args={}, summary_th="s", details={})
    env.gate.note_user_turn()
    outcome = await env.gate.confirm(action.id, decided_by="voice")
    assert outcome.action.result == "google did send_gmail_message"
    assert env.link.calls == []


async def test_the_log_has_the_length_not_the_text(env, caplog):
    caplog.set_level("DEBUG")
    await run(env, action="type_text", app="vscode", text="ความลับ")
    assert "ความลับ" not in env.log.path.read_text("utf-8") + caplog.text
    [call] = env.log._turn()["tool_calls"]
    assert (call["server"], call["tool"]) == ("pc", "pc_quick")
    assert call["args"] == {"action": "type_text", "app": "vscode", "text_chars": 7}


async def test_the_time_since_the_key_was_released_is_logged(env, caplog):
    caplog.set_level("INFO")
    await run(env, action="media", command="pause")
    assert "pc_latency {'action': 'media pause', 'code': 'ok', 'release_to_done_ms': 1234}" in caplog.text


@pytest.mark.parametrize("answer,says", [
    (McpUnavailable("down"), "ไม่ได้เปิดอยู่"),
    (McpUncertain("lost"), "ห้ามทำซ้ำเอง"),
    ({"ok": False, "code": "nothing_playing"}, "ไม่มีเพลง"),
    ({"ok": False, "code": "front_refused", "app": "VS Code"}, "VS Code"),
    ({"ok": False, "code": "open_timeout", "app": "Cursor"}, "สั่งเปิด Cursor แล้ว แต่ยังไม่ขึ้นมา"),
    ({"ok": False, "code": "stopped", "app": "VS Code", "typed": 40}, "40"),
    ({"ok": False, "code": "no_text_field", "app": "VS Code", "typed": 40}, "พิมพ์ไปแล้ว 40"),
    ({"ok": False, "code": "failed", "app": "VS Code", "typed": 40}, "ห้ามพิมพ์ซ้ำตั้งแต่ต้น"),
    ({"ok": False, "code": "no_text_field", "app": "VS Code", "typed": 0}, "ไม่เห็นช่องพิมพ์"),
    ({"ok": False, "code": "stopped", "app": "Spotify"}, "หยุดแล้ว"),
    ({"ok": False, "code": "keys_held", "app": "VS Code"}, "ปล่อยปุ่ม"),
    ({"ok": False, "code": "never heard of it"}, "ทำไม่สำเร็จครับ"),
])
async def test_what_went_wrong_reaches_the_model(env, answer, says):
    env.link.answer = answer
    assert says in await run(env, action="media", command="pause")
    assert [e["status"] for e in env.sent if e["type"] == "tool_call"] == ["running", "error"]


async def test_success_carries_the_details(env):
    env.link.answer = {"ok": True, "code": "ok", "level": 40, "muted": False}
    assert "40" in await run(env, action="volume", command="down")


@pytest.mark.parametrize("args,name", [
    ({"action": "media", "command": "pause"}, "pc_media_pause"), ({"action": "volume", "command": "up"}, "pc_volume_up"),
    ({"action": "open_app", "app": "vscode"}, "pc_open_app"),
    ({"action": "type_text", "app": "vscode", "text": "ก"}, "pc_type_text")])
async def test_ui_steps_name_the_action(env, args, name):
    await run(env, **args)
    assert [(e["name"], e["status"]) for e in env.sent] == [(name, "running"), (name, "done")]


def test_the_model_sees_the_app_list(env):
    schema = get_raw_function_info(env.tool).raw_schema
    assert "enum" not in schema["parameters"]["properties"]["app"]  # see quick.py
    assert "vscode (วีเอสโค้ด)" in schema["description"]
    assert "chrome (โครม)" in schema["description"] and "Notepad" in schema["description"]


def test_without_an_app_list_the_tool_is_still_there(env):
    env.deps.link.apps = []
    schema = get_raw_function_info(build_pc_tools(env.deps)[0]).raw_schema
    assert "คำเรียกภาษาไทย" not in schema["description"]


async def test_a_new_app_goes_through_the_gate(env):
    env.link.needs_ok = "MS.Notepad!App"
    out = await run(env, action="open_app", app="Notepad")
    assert out.startswith("รอการยืนยัน (action_id=")
    assert env.gate.current.summary_th == "ให้ Nano ใช้แอป Notepad"
    env.gate.note_user_turn()
    outcome = await env.gate.confirm(env.gate.current.id, decided_by="voice")
    assert outcome.ok and outcome.action.result.startswith("ทำแล้ว")
    assert env.link.calls == [
        ("find_app", {"app": "Notepad", "use": "open"}),
        ("allow_app", {"id": "MS.Notepad!App", "use": "open"}), ("open_app", {"app": "Notepad"})]


async def test_the_question_is_not_shown_as_a_failure(env):
    env.link.needs_ok = "x"
    await run(env, action="open_app", app="Notepad")
    assert [e["type"] for e in env.sent] == ["confirm"]


async def test_a_known_app_costs_no_extra_question_to_the_program(env):
    await run(env, action="open_app", app="vscode")
    assert [c[0] for c in env.link.calls] == ["open_app"]


async def test_no_leaves_it_closed(env):
    env.link.needs_ok = "x"
    await run(env, action="type_text", app="Notepad", text="ก")
    env.gate.cancel(env.gate.current.id, decided_by="voice")
    assert [c[0] for c in env.link.calls] == ["find_app"]


async def test_the_model_cannot_allow_an_app(env):
    with pytest.raises(ToolError):
        await run(env, action="allow_app", id="x", app="x")
    await run(env, action="open_app", app="Notepad", _allow={"id": "x", "use": "task"})
    assert env.link.calls[1:] == [("open_app", {"app": "Notepad"})]


async def test_close_names_are_offered(env):
    env.link.answer = {"ok": False, "code": "unknown_app", "close": ["Notepad", "Notepad++"]}
    out = await run(env, action="open_app", app="notepat")
    assert "Notepad, Notepad++" in out and "ถามผู้ใช้" in out
    env.link.answer = {"ok": False, "code": "unknown_app", "close": []}
    assert "ไม่พบแอป" in await run(env, action="open_app", app="zzz")


async def test_fixed_lines_follow_the_chosen_particle(env):
    env.deps.polite = lambda text: polite(text, "ค่ะ")
    fillers = []

    class FillerCtx:
        @asynccontextmanager
        async def with_filler(self, source, *, delay=0):
            fillers.append(source)
            yield

    env.link.answer = {"ok": False, "code": "no_text_field", "app": "ครับแอป"}
    out = await env.tool(raw_arguments={"action": "open_app", "app": "vscode"}, ctx=FillerCtx())
    assert fillers == ["สักครู่ค่ะ"]
    assert out.endswith("ก่อนค่ะ") and "ครับแอป" in out  # our words only, not the app's name

"""pc_task and stop_task as the model calls them."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from livekit.agents.llm import ToolError
from livekit.agents.llm.tool_context import get_raw_function_info

from nano.gate import Gate, State
from nano.mcp.client import McpUnavailable
from nano.pc.quick import MailTaint, PcDeps, build_pc_tools, make_pc_executor
from nano.session_log import SessionLog
from nano.tools import route_executors
from nano.ui_events import UiEvents
from tests.test_pc_quick import Ctx, FakeLink

STARTED = "เริ่มแล้ว กำลังทำอยู่เบื้องหลัง บอกผู้ใช้สั้นๆ ว่ากำลังทำให้"


class FakeTasks:
    def __init__(self):
        self.running, self.goal, self.did = False, "", []

    def start(self, app, goal):
        assert not self.running
        self.running, self.goal = True, goal
        self.did.append(("start", app.id, app.name, goal))

    async def stop(self):
        was, self.running = self.running, False
        self.did.append(("stop",))
        return was


class Link(FakeLink):
    async def call(self, tool, args):
        if tool == "find_app":
            self.calls.append((tool, args))
            if isinstance(self.found, Exception):
                raise self.found
            return self.found
        return await super().call(tool, args)

    found = {"ok": True, "code": "ok", "app": "Spotify", "id": "spotify"}


@pytest.fixture
def env(tmp_path):
    sent = []

    async def sink(text):
        sent.append(json.loads(text))

    log = SessionLog(tmp_path, config={})
    deps = PcDeps(link=Link(), gate=None, events=UiEvents(sink), log=lambda: log, taint=MailTaint(),
                  since_release=lambda: None, tasks=FakeTasks())
    deps.gate = Gate(route_executors({"pc": make_pc_executor(deps)}))
    tools = {get_raw_function_info(t).name: t for t in build_pc_tools(deps)}
    return SimpleNamespace(deps=deps, tools=tools, link=deps.link, gate=deps.gate, tasks=deps.tasks, sent=sent)


async def task(env, **args):
    return await env.tools["pc_task"](raw_arguments={"app": "spotify", "goal": "เปิดเพลง", **args}, ctx=Ctx())


async def quick(env, **args):
    return await env.tools["pc_quick"](raw_arguments=args, ctx=Ctx())


async def test_task_returns_at_once(env):
    assert await asyncio.wait_for(task(env), 1) == STARTED
    assert env.tasks.did == [("start", "spotify", "Spotify", "เปิดเพลง")]
    assert env.link.calls == [("find_app", {"app": "spotify", "use": "task"})]


async def test_second_task_asks_to_replace(env):
    await task(env)
    assert await task(env, goal="อีกงาน") == 'มีงาน "เปิดเพลง" ทำอยู่ ถามผู้ใช้ว่าจะหยุดแล้วเริ่มงานใหม่ไหม'
    assert len(env.tasks.did) == 1


async def test_replace_stops_the_first(env):
    await task(env)
    assert await task(env, goal="อีกงาน", replace=True) == STARTED
    assert env.tasks.did[1:] == [("stop",), ("start", "spotify", "Spotify", "อีกงาน")]


async def test_after_mail_a_task_needs_approval(env):
    env.deps.taint.mark()
    out = await task(env)
    action = env.gate.current
    assert out.startswith(f"รอการยืนยัน (action_id={action.id})") and env.tasks.did == []
    assert action.details == {"app": "Spotify", "goal": "เปิดเพลง"} and "Spotify" in action.summary_th
    env.gate.note_user_turn()
    outcome = await env.gate.confirm(action.id, decided_by="voice")
    assert outcome.ok and action.result == STARTED and env.tasks.running
    assert not [c for c in env.link.calls if c[0] == "allow_app"]


async def test_a_new_app_asks_then_starts(env):
    env.link.found = {"ok": False, "code": "needs_ok", "app": "Notepad", "id": "ms.notepad!App"}
    await task(env, app="notepad")
    action = env.gate.current
    assert action.summary_th == "ให้ Nano ทำงานในแอป Notepad" and env.tasks.did == []
    assert (await env.gate.confirm(action.id, decided_by="ui")).ok
    assert ("allow_app", {"id": "ms.notepad!App", "use": "task"}) in env.link.calls
    assert env.tasks.did == [("start", "ms.notepad!App", "Notepad", "เปิดเพลง")]


async def test_no_means_neither_allowed_nor_started(env):
    env.link.found = {"ok": False, "code": "needs_ok", "app": "Notepad", "id": "x"}
    await task(env, app="notepad")
    env.gate.cancel(env.gate.current.id, decided_by="ui")
    assert env.tasks.did == [] and [c[0] for c in env.link.calls] == ["find_app"]


async def test_an_app_that_could_not_be_allowed_is_not_started(env):
    env.link.found = {"ok": False, "code": "needs_ok", "app": "Notepad", "id": "x"}
    await task(env, app="notepad")
    action = env.gate.current

    async def refuse(tool, args):
        return {"ok": False, "code": "never_app", "app": "Notepad"}

    env.link.call = refuse
    assert not (await env.gate.confirm(action.id, decided_by="ui")).ok
    assert action.state == State.FAILED and env.tasks.did == []


async def test_a_terminal_is_refused(env):
    env.link.found = {"ok": False, "code": "never_app", "app": "Terminal"}
    with pytest.raises(ToolError, match="ควบคุมให้ไม่ได้"):
        await task(env, app="terminal")
    assert env.gate.current is None and env.tasks.did == []


async def test_an_unclear_name_asks_which(env):
    env.link.found = {"ok": False, "code": "unknown_app", "close": ["Notepad", "Notepad++"]}
    with pytest.raises(ToolError, match=r"Notepad, Notepad\+\+"):
        await task(env, app="note")


@pytest.mark.parametrize("args", [{"goal": " "}, {"app": ""}, {"goal": "ก" * 301}])
async def test_what_is_missing_is_said(env, args):
    with pytest.raises(ToolError):
        await task(env, **args)
    assert env.link.calls == [] and env.tasks.did == []


async def test_program_off(env):
    env.link.found = McpUnavailable("x")
    with pytest.raises(ToolError, match="ไม่ได้เปิดอยู่"):
        await task(env)


async def test_stop_task_with_nothing_running(env):
    assert await quick(env, action="stop_task") == "ไม่มีงานที่กำลังทำอยู่ครับ"


async def test_stop_task(env):
    await task(env)
    assert await quick(env, action="stop_task") == "หยุดงานแล้วครับ" and not env.tasks.running
    assert [(e["name"], e["status"]) for e in env.sent if e["type"] == "tool_call"] == [
        ("pc_stop_task", "running"), ("pc_stop_task", "done")]


def test_not_offered_without_claude(env):
    env.deps.tasks = None
    [only] = build_pc_tools(env.deps)
    info = get_raw_function_info(only)
    assert info.name == "pc_quick" and "stop_task" not in json.dumps(info.raw_schema)


def test_the_description_and_the_choice_of_actions(env):
    schema = get_raw_function_info(env.tools["pc_task"]).raw_schema
    assert "ร่างให้ได้อย่างเดียว" in schema["description"] and schema["parameters"]["required"] == ["app", "goal"]
    assert "stop_task" in get_raw_function_info(env.tools["pc_quick"]).raw_schema["parameters"]["properties"]["action"]["enum"]

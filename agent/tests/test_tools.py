import json
from contextlib import asynccontextmanager

import pytest
from livekit.agents.llm import ToolError
from livekit.agents.llm.tool_context import get_raw_function_info

from nano.gate import Gate
from nano.mcp.client import McpClient
from nano.session_log import SessionLog
from nano.tools import (
    GOOGLE_UNAVAILABLE_TH,
    UNSUPPORTED_TH,
    ToolDeps,
    build_tools,
    make_executor,
)
from nano.ui_events import UiEvents
from tests.fakes import workspace_mcp_server as fake
from tests.test_mcp_client import make_cfg


class StubCtx:
    def __init__(self):
        self.interruptions_disallowed = False

    @asynccontextmanager
    async def with_filler(self, source, *, delay=0):
        yield

    def disallow_interruptions(self):
        self.interruptions_disallowed = True


@pytest.fixture
async def env(serve_app, tmp_path):
    fake.CALLS.clear()
    cfg = make_cfg(serve_app(fake.build_app))
    client = McpClient(cfg, timeout_s=5)
    await client.connect()
    sent: list[dict] = []

    async def sink(text):
        sent.append(json.loads(text))

    events = UiEvents(sink)
    log = SessionLog(tmp_path, config={})
    log.start_turn("hi")
    deps = ToolDeps(client=client, cfg=cfg, gate=None, events=events, log=lambda: log)
    deps.gate = Gate(make_executor(deps))
    tools = {get_raw_function_info(t).name: t for t in build_tools(deps)}
    yield deps, tools, sent, log
    await client.aclose()


async def run(tools, name, args, ctx=None):
    return await tools[name](raw_arguments=args, ctx=ctx or StubCtx())


async def test_read_tool_shapes_and_emits_card(env):
    deps, tools, sent, log = env
    out = await run(tools, "search_gmail_messages", {"query": "in:inbox"})
    assert out.startswith("<untrusted_mail_data>")
    assert fake.CALLS[-1] == ("search_gmail_messages", {"query": "in:inbox", "include_headers": True})
    kinds = [(e["type"], e.get("status") or e.get("card")) for e in sent]
    assert kinds == [("tool_call", "running"), ("card", "emails"), ("tool_call", "done")]
    assert len(next(e for e in sent if e["type"] == "card")["items"]) == 2
    calls = log._turn()["tool_calls"]
    assert len(calls) == 1 and calls[0]["tool"] == "search_gmail_messages"
    assert calls[0]["args"]["include_headers"] is True


SEND = {"to": "a@example.com", "subject": "Hi", "body": "Hello there"}


async def test_write_tool_returns_readback_and_does_not_call_mcp(env):
    deps, tools, sent, _ = env
    out = await run(tools, "send_gmail_message", SEND)
    assert out.startswith("รอการยืนยัน (action_id=")
    assert not [c for c in fake.CALLS if c[0] == "send_gmail_message"]
    assert any(e["type"] == "confirm" for e in sent)
    assert deps.gate.current.tool == "send_gmail_message"


async def test_confirm_tool_executes_write_once(env):
    deps, tools, sent, _ = env
    await run(tools, "send_gmail_message", SEND)
    ctx = StubCtx()
    action_id = deps.gate.current.id
    deps.gate.note_user_turn()
    out = await run(tools, "confirm_pending_action", {"action_id": action_id}, ctx)
    assert out.startswith("เรียบร้อยแล้วครับ")
    assert ctx.interruptions_disallowed
    assert [c[0] for c in fake.CALLS].count("send_gmail_message") == 1
    again = await run(tools, "confirm_pending_action", {"action_id": action_id})
    assert not again.startswith("เรียบร้อยแล้วครับ")
    assert [c[0] for c in fake.CALLS].count("send_gmail_message") == 1


async def test_cancel_tool_cancels(env):
    deps, tools, _, _ = env
    await run(tools, "send_gmail_message", SEND)
    deps.gate.note_user_turn()
    out = await run(tools, "cancel_pending_action", {"action_id": deps.gate.current.id})
    assert out == "ยกเลิกแล้วครับ"
    assert deps.gate.current is None
    assert not [c for c in fake.CALLS if c[0] == "send_gmail_message"]


async def test_manage_event_move_is_rejected(env):
    deps, tools, _, _ = env
    with pytest.raises(ToolError, match=UNSUPPORTED_TH):
        await run(tools, "manage_event", {"action": "move", "event_id": "e1"})
    assert deps.gate.current is None


async def test_manage_event_create_without_times_asks_for_them(env):
    deps, tools, _, _ = env
    with pytest.raises(ToolError) as exc:
        await run(tools, "manage_event", {"action": "create", "summary": "x"})
    assert str(exc.value) == "ต้องการเวลาเริ่มและเวลาสิ้นสุดของนัดก่อนครับ"
    assert deps.gate.current is None


async def test_auth_required_reports_google_unavailable(env):
    _, tools, sent, _ = env
    with pytest.raises(ToolError) as exc:
        await run(tools, "search_contacts", {"query": "AUTH"})
    assert str(exc.value) == GOOGLE_UNAVAILABLE_TH
    assert any(
        e["type"] == "health" and e["component"] == "google" and e["ok"] is False for e in sent
    )


async def test_tool_schemas_are_trimmed(env):
    _, tools, _, _ = env
    props = get_raw_function_info(tools["manage_event"]).raw_schema["parameters"]["properties"]
    assert "send_updates" not in props and "user_google_email" not in props
    assert "action" in props


async def test_executor_auth_required_fails_action_and_reports_health(env):
    from nano.gate import State

    deps, _, sent, _ = env
    action = deps.gate.propose(
        server="google", tool="search_contacts", args={"query": "AUTH"}, summary_th="x", details={}
    )
    deps.gate.note_user_turn()
    outcome = await deps.gate.confirm(action.id, decided_by="voice")
    assert not outcome.ok and action.state == State.FAILED
    assert any(e["type"] == "health" and e["ok"] is False for e in sent)


async def test_confirm_in_same_turn_is_rejected(env):
    deps, tools, _, _ = env
    await run(tools, "send_gmail_message", SEND)
    out = await run(tools, "confirm_pending_action", {"action_id": deps.gate.current.id})
    assert out == "ต้องให้ผู้ใช้ยืนยันก่อนครับ"
    assert not [c for c in fake.CALLS if c[0] == "send_gmail_message"]
    assert deps.gate.current is not None


async def test_card_parser_failure_does_not_discard_result(env, monkeypatch):
    import nano.tools as nt

    def boom(_raw):
        raise ValueError("bad")

    monkeypatch.setitem(nt._CARD_PARSERS, "emails", boom)
    _, tools, sent, log = env
    out = await run(tools, "search_gmail_messages", {"query": "in:inbox"})
    assert out.startswith("<untrusted_mail_data>")
    kinds = [(e["type"], e.get("status")) for e in sent]
    assert ("tool_call", "done") in kinds and ("tool_call", "error") not in kinds
    assert not any(e["type"] == "card" for e in sent)
    assert len(log._turn()["tool_calls"]) == 1


async def test_fixed_lines_follow_the_chosen_particle(env):
    from nano.speech_style import polite

    deps, _, _, _ = env
    deps.polite = lambda text: polite(text, "ค่ะ")
    tools = {get_raw_function_info(t).name: t for t in build_tools(deps)}
    fillers: list[str] = []

    class FillerCtx(StubCtx):
        @asynccontextmanager
        async def with_filler(self, source, *, delay=0):
            fillers.append(source)
            yield

    await run(tools, "search_gmail_messages", {"query": "in:inbox"}, FillerCtx())
    assert fillers == ["ขอเช็คให้สักครู่ค่ะ"]
    with pytest.raises(ToolError, match="ค่ะ"):
        await run(tools, "search_contacts", {"query": "AUTH"})
    with pytest.raises(ToolError, match="ฉันยังทำให้ไม่ได้ค่ะ"):
        await run(tools, "manage_event", {"action": "move", "event_id": "e1"})
    with pytest.raises(ToolError, match="ก่อนค่ะ"):
        await run(tools, "manage_event", {"action": "create", "summary": "x"})
    await run(tools, "send_gmail_message", SEND)
    deps.gate.note_user_turn()
    out = await run(tools, "cancel_pending_action", {"action_id": deps.gate.current.id})
    assert out == "ยกเลิกแล้วค่ะ"


async def test_reading_mail_is_reported_and_reading_the_calendar_is_not(env):
    deps, tools, _, _ = env
    seen = []
    deps.on_mail_read = lambda: seen.append("mail")
    await run(tools, "get_events", {})
    assert seen == []
    await run(tools, "search_gmail_messages", {"query": "in:inbox"})
    assert seen == ["mail"]


async def test_confirm_without_an_id_takes_the_open_one(env):
    deps, tools, _, _ = env
    await run(tools, "send_gmail_message", SEND)
    deps.gate.note_user_turn()
    assert (await run(tools, "confirm_pending_action", {})).startswith("เรียบร้อยแล้วครับ")
    assert await run(tools, "confirm_pending_action", {}) == "ไม่พบรายการที่รอยืนยันครับ"
    await run(tools, "send_gmail_message", SEND)
    assert await run(tools, "cancel_pending_action", {"action_id": ""}) == "ยกเลิกแล้วครับ"
    for name in ("confirm_pending_action", "cancel_pending_action"):
        assert get_raw_function_info(tools[name]).raw_schema["parameters"].get("required", []) == []


async def test_approving_a_step_is_not_called_done(env):
    deps, tools, _, _ = env

    async def step(action):
        return "อนุญาตแล้ว งานกำลังทำต่อ"

    deps.gate._executor = step
    deps.gate.propose(server="pc_task", tool="press", args={}, summary_th="กด x", details={})
    deps.gate.note_user_turn()
    assert await run(tools, "confirm_pending_action", {}) == "อนุญาตแล้ว งานกำลังทำต่อ"


async def test_starting_a_task_by_voice_is_not_called_done(env):
    deps, tools, _, _ = env

    async def start(action):
        return "เริ่มแล้ว"

    deps.gate._executor = start
    deps.gate.propose(server="pc", tool="pc_task", args={}, summary_th="x", details={})
    deps.gate.note_user_turn()
    assert await run(tools, "confirm_pending_action", {}) == "เริ่มแล้ว"

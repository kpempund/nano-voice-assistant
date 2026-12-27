import asyncio
import json

from nano.gate import PendingAction, State
from nano.ui_events import TOPIC, UiEvents


def make_action(state=State.PENDING):
    return PendingAction(
        id="a1", server="workspace", tool="send_gmail_message", args={"to": "a@example.com"},
        summary_th="ส่งอีเมลถึงสมชายครับ", details={"to": "a@example.com"},
        created_at=100.0, expires_at=160.0, state=state,
    )


def rig(clock=lambda: 100.0):
    sent = []

    async def sink(text):
        sent.append(text)

    return sent, UiEvents(sink, clock=clock)


def test_topic():
    assert TOPIC == "nano.events"


def test_payload_is_versioned():
    sent, ui = rig()
    asyncio.run(ui.emit("x", a=1))
    assert json.loads(sent[0]) == {"v": 1, "type": "x", "a": 1}
    asyncio.run(ui.emit("y", text="สวัสดี"))
    assert "สวัสดี" in sent[1]


def test_confirm_payload():
    sent, ui = rig()
    asyncio.run(ui.confirm(make_action()))
    assert json.loads(sent[0]) == {
        "v": 1, "type": "confirm",
        "action": {"id": "a1", "tool": "send_gmail_message", "summary": "ส่งอีเมลถึงสมชายครับ",
                   "details": {"to": "a@example.com"}, "expires_in_s": 60},
    }


def test_confirm_expires_in_uses_clock_and_floors_at_zero():
    sent, ui = rig(clock=lambda: 130.4)
    asyncio.run(ui.confirm(make_action()))
    assert json.loads(sent[0])["action"]["expires_in_s"] == 30
    sent, ui = rig(clock=lambda: 999.0)
    asyncio.run(ui.confirm(make_action()))
    assert json.loads(sent[0])["action"]["expires_in_s"] == 0


def test_confirm_update_and_others():
    sent, ui = rig()

    async def go():
        await ui.confirm_update(make_action(State.DONE))
        await ui.tool_call("get_events", "running")
        await ui.card("events", [{"title": "t"}])
        await ui.latency(asr_ms=1, llm_ttft_ms=None, tts_first_ms=3, total_ms=4)
        await ui.health("asr", True)
        await ui.error("E1", "boom")

    asyncio.run(go())
    got = [json.loads(s) for s in sent]
    assert got[0] == {"v": 1, "type": "confirm_update", "id": "a1", "state": "DONE"}
    assert got[1] == {"v": 1, "type": "tool_call", "name": "get_events", "status": "running"}
    assert got[2] == {"v": 1, "type": "card", "card": "events", "items": [{"title": "t"}]}
    assert got[3] == {"v": 1, "type": "latency", "asr_ms": 1, "llm_ttft_ms": None,
                      "tts_first_ms": 3, "total_ms": 4}
    assert got[4] == {"v": 1, "type": "health", "component": "asr", "ok": True, "detail": ""}
    assert got[5] == {"v": 1, "type": "error", "code": "E1", "message": "boom"}


def test_sink_failure_is_swallowed():
    async def bad(text):
        raise RuntimeError("down")

    asyncio.run(UiEvents(bad).emit("x"))


def test_health_remembers_latest_per_component_and_resends():
    sent = []

    async def sink(text):
        sent.append(json.loads(text))

    ui = UiEvents(sink)

    async def go():
        await ui.health("google", False, "down")
        await ui.health("asr", True, "connected")
        await ui.health("google", True, "connected")
        assert ui.last_health["google"]["ok"] is True
        sent.clear()
        await ui.resend_health()

    asyncio.run(go())
    assert sorted((e["component"], e["ok"]) for e in sent) == [("asr", True), ("google", True)]
    assert all(e["type"] == "health" and e["v"] == 1 for e in sent)


def test_a_pc_task_is_sent_and_kept_until_it_ends():
    sent, ui = rig()
    task = {"id": "t", "app": "Spotify", "goal": "g", "step": "Looking", "steps_done": 1}

    async def go():
        await ui.pc_task(**task, state="waiting")
        await ui.resend_health()
        await ui.pc_task(**task, state="done")
        await ui.resend_health()

    asyncio.run(go())
    assert [json.loads(s) for s in sent] == [
        {"v": 1, "type": "pc_task", **task, "state": state} for state in ("waiting", "waiting", "done")]

import asyncio
import json
from types import SimpleNamespace

import pytest

from nano.gate import Gate, State
from nano.metrics import TurnTimer
from nano.session_log import SessionLog
from nano.turns import MIN_HOLD_S, RELEASE_TAIL_S, TurnController
from nano.ui_events import UiEvents


class FakeSession:
    def __init__(self, calls: list, transcript: str = "สวัสดีครับ") -> None:
        self.calls = calls
        self.transcript = transcript
        self.chat_ctx_resets = 0
        self.replies: list[str] = []
        self.agent_state = "listening"
        self.current_speech = None
        owner = self

        class _Input:
            def set_audio_enabled(self, on: bool) -> None:
                calls.append(("audio", on))

        class _Agent:
            async def update_chat_ctx(self, ctx) -> None:
                owner.chat_ctx_resets += 1
                calls.append(("reset_ctx", len(ctx.items)))

        self.input = _Input()
        self.current_agent = _Agent()

    def interrupt(self):
        self.calls.append("interrupt")

    def clear_user_turn(self):
        self.calls.append("clear_user_turn")

    async def commit_user_turn(self, *, transcript_timeout, stt_flush_duration):
        self.calls.append(("commit", transcript_timeout, stt_flush_duration))
        return self.transcript

    def generate_reply(self, *, instructions):
        self.replies.append(instructions)
        self.calls.append("generate_reply")


def make(tmp_path, *, executed=None, transcript="สวัสดีครับ", clock=None, applied=None,
         outcome=None, sent_events=None):
    calls: list = []
    session = FakeSession(calls, transcript)
    sent: list[dict] = []

    async def sink(text):
        sent.append(json.loads(text))

    async def execute(action):
        if executed is not None:
            executed.append(action.id)
        return "ok-result"

    async def sleep(s):
        calls.append(("sleep", s))
        await asyncio.sleep(0)

    gate = Gate(execute)
    logs: list[SessionLog] = []

    def new_log():
        log = SessionLog(tmp_path, config={})
        logs.append(log)
        return log

    async def on_apply_settings():
        if applied is not None:
            applied.append(1)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    if sent_events is not None:
        sent = sent_events

    ctl = TurnController(session, gate=gate, events=UiEvents(sink), new_log=new_log,
                         timer=TurnTimer(), sleep=sleep, on_apply_settings=on_apply_settings,
                         on_new_session=on_apply_settings,
                         **({"clock": clock} if clock else {}))
    return ctl, session, gate, calls, logs


def propose(gate):
    return gate.propose(server="google", tool="send_gmail_message", args={}, summary_th="s", details={})


async def test_end_turn_waits_for_release_tail_before_disabling_audio(tmp_path):
    ctl, session, gate, calls, logs = make(tmp_path)
    out = await ctl.end_turn()
    assert out == "สวัสดีครับ"
    assert calls == [("sleep", RELEASE_TAIL_S), ("audio", False), ("commit", 2.5, 0.2)]
    assert RELEASE_TAIL_S == 0.2
    assert ctl.log._data["turns"][0]["user"]["final"] == "สวัสดีครับ"


async def test_start_turn_barges_in(tmp_path):
    ctl, session, gate, calls, logs = make(tmp_path)
    assert await ctl.start_turn() == "ok"
    assert calls == ["interrupt", "clear_user_turn", ("audio", True)]


async def test_cancel_turn_logs_cancelled_turn(tmp_path):
    ctl, session, gate, calls, logs = make(tmp_path)
    assert await ctl.cancel_turn() == "ok"
    assert calls == [("audio", False), "clear_user_turn"]
    assert ctl.log._data["turns"][0]["user"]["cancelled"] is True


async def test_confirm_decision_approve(tmp_path):
    executed: list[str] = []
    ctl, session, gate, calls, logs = make(tmp_path, executed=executed)
    a = propose(gate)
    out = await ctl.confirm_decision(json.dumps({"action_id": a.id, "decision": "approve"}))
    assert out == "ok" and executed == [a.id]
    assert a.decided_by == "ui" and a.state == State.DONE
    assert len(session.replies) == 1 and "เรียบร้อยแล้วครับ" in session.replies[0]


async def test_what_an_approved_command_printed_is_told(tmp_path):
    ctl, session, gate, calls, logs = make(tmp_path, executed=[])
    a = gate.propose(server="shell", tool="run_command", args={}, summary_th="s", details={})
    assert await ctl.confirm_decision(json.dumps({"action_id": a.id, "decision": "approve"})) == "ok"
    assert a.result and a.result in session.replies[0]


async def test_confirm_decision_cancel(tmp_path):
    executed: list[str] = []
    ctl, session, gate, calls, logs = make(tmp_path, executed=executed)
    a = propose(gate)
    out = await ctl.confirm_decision(json.dumps({"action_id": a.id, "decision": "cancel"}))
    assert out == "ok" and executed == []
    assert a.state == State.CANCELLED and a.decided_by == "ui"
    # said aloud, which also tells the model: it would go on waiting for an answer otherwise
    assert len(session.replies) == 1 and "ยกเลิก" in session.replies[0]


async def test_confirm_decision_bad_payload(tmp_path):
    ctl, *_ = make(tmp_path)
    assert await ctl.confirm_decision("{") == "error: bad payload"
    assert await ctl.confirm_decision('{"action_id":"x","decision":"maybe"}') == "error: bad payload"
    assert await ctl.confirm_decision("[1]") == "error: bad payload"


async def test_confirm_decision_failed_approve_reports_error(tmp_path):
    ctl, session, gate, calls, logs = make(tmp_path)
    out = await ctl.confirm_decision(json.dumps({"action_id": "nope", "decision": "approve"}))
    assert out.startswith("error:") and session.replies == []


async def test_new_session_resets_everything(tmp_path):
    ctl, session, gate, calls, logs = make(tmp_path)
    a = propose(gate)
    old = ctl.log
    assert await ctl.new_session() == "ok"
    assert a.state == State.CANCELLED and a.decided_by == "new_session"
    assert session.chat_ctx_resets == 1
    assert "interrupt" in calls
    assert old._data["ended_at"] is not None
    assert ctl.log is not old and ctl.log.session_id != old.session_id
    assert ctl.log.path.exists()


async def test_short_tap_skips_release_tail_and_commit(tmp_path):
    now = [100.0]
    ctl, session, gate, calls, logs = make(tmp_path, clock=lambda: now[0])
    await ctl.start_turn()
    calls.clear()
    now[0] += 0.1
    assert await ctl.end_turn() == ""
    assert calls == [("audio", False), "clear_user_turn"]
    assert not ctl.log._data["turns"]


async def test_hold_past_minimum_behaves_as_before(tmp_path):
    now = [100.0]
    ctl, session, gate, calls, logs = make(tmp_path, clock=lambda: now[0])
    await ctl.start_turn()
    calls.clear()
    now[0] += 0.5
    assert await ctl.end_turn() == "สวัสดีครับ"
    assert calls == [("sleep", RELEASE_TAIL_S), ("audio", False), ("commit", 2.5, 0.2)]
    assert MIN_HOLD_S == 0.3


async def test_ui_decision_is_reported_with_the_chosen_particle(tmp_path):
    ctl, session, gate, calls, logs = make(tmp_path)
    ctl.polite = lambda text: text.replace("ครับ", "ค่ะ")
    a = propose(gate)
    await ctl.confirm_decision(json.dumps({"action_id": a.id, "decision": "approve"}))
    assert "เรียบร้อยแล้วค่ะ" in session.replies[0]


async def test_a_step_of_a_pc_task_approved_by_button_says_nothing(tmp_path):
    ctl, session, gate, *_ = make(tmp_path)
    a = gate.propose(server="pc_task", tool="press", args={}, summary_th="กด x", details={})
    assert await ctl.confirm_decision(json.dumps({"action_id": a.id, "decision": "approve"})) == "ok"
    assert a.state == State.DONE and session.replies == []


async def test_a_step_of_a_pc_task_cancelled_by_button_says_nothing(tmp_path):
    ctl, session, gate, *_ = make(tmp_path)
    a = gate.propose(server="pc_task", tool="press", args={}, summary_th="กด x", details={})
    assert await ctl.confirm_decision(json.dumps({"action_id": a.id, "decision": "cancel"})) == "ok"
    assert a.state == State.CANCELLED and session.replies == []


async def test_holding_while_the_talk_key_is_down(tmp_path):
    ctl, *_ = make(tmp_path)
    assert not ctl.holding
    await ctl.start_turn()
    assert ctl.holding
    await ctl.end_turn()
    assert not ctl.holding
    await ctl.start_turn()
    await ctl.cancel_turn()
    assert not ctl.holding


async def test_new_session_and_the_stop_button_stop_the_task(tmp_path):
    ctl, session, gate, calls, _ = make(tmp_path)

    async def stop():
        calls.append("stop task")
        return True

    ctl.stop_task = stop
    assert await ctl.stop_pc_task() == "ok" and calls == ["stop task"]
    await ctl.new_session()
    assert calls.count("stop task") == 2


async def test_starting_a_task_by_button_is_not_called_done(tmp_path):
    ctl, session, gate, *_ = make(tmp_path)
    a = gate.propose(server="pc", tool="pc_task", args={}, summary_th="x", details={})
    await ctl.confirm_decision(json.dumps({"action_id": a.id, "decision": "approve"}))
    assert "ok-result" in session.replies[0] and "เรียบร้อย" not in session.replies[0]


async def test_pressing_to_talk_begins_a_turn_at_the_gate(tmp_path):
    ctl, session, gate, calls, logs = make(tmp_path)
    question = gate.propose(server="pc_task", tool="press", args={}, summary_th="s", details={}, heard=False)
    await ctl.start_turn()
    gate.heard(question)
    gate.note_user_turn()
    assert not (await gate.confirm(question.id, decided_by="voice")).ok
    await ctl.start_turn()
    gate.note_user_turn()
    assert (await gate.confirm(question.id, decided_by="voice")).ok


async def settle():
    for _ in range(10):
        await asyncio.sleep(0)


async def test_apply_settings_takes_effect_at_once_and_keeps_the_conversation(tmp_path):
    applied: list[int] = []
    ctl, session, gate, calls, logs = make(tmp_path, applied=applied)
    a = propose(gate)
    assert await ctl.apply_settings() == "ok"
    assert applied == [1]
    assert session.chat_ctx_resets == 0 and "interrupt" not in calls
    assert a.state == State.PENDING and ctl.log is logs[0]


async def test_apply_settings_waits_for_the_reply_to_end(tmp_path):
    applied: list[int] = []
    ctl, session, *_ = make(tmp_path, applied=applied)
    session.agent_state, session.current_speech = "speaking", object()
    assert await ctl.apply_settings() == "later"
    await settle()
    assert applied == []
    session.agent_state = "listening"  # between a tool call and its answer
    await settle()
    assert applied == []
    session.current_speech = None
    await settle()
    assert applied == [1]


async def test_two_saves_during_one_reply_apply_once(tmp_path):
    applied: list[int] = []
    ctl, session, *_ = make(tmp_path, applied=applied)
    session.agent_state = "thinking"
    assert await ctl.apply_settings() == "later"
    assert await ctl.apply_settings() == "later"
    session.agent_state = "listening"
    await settle()
    assert applied == [1]


async def test_closing_drops_a_save_that_is_still_waiting(tmp_path):
    applied: list[int] = []
    ctl, session, *_ = make(tmp_path, applied=applied)
    session.agent_state = "speaking"
    await ctl.apply_settings()
    await ctl.aclose()
    session.agent_state = "listening"
    await settle()
    assert applied == []


def errors_in(sent: list[dict]) -> list[str]:
    return [e["code"] for e in sent if e["type"] == "error"]


async def test_a_recognizer_that_is_not_installed_is_answered_to_the_save(tmp_path):
    sent: list[dict] = []
    ctl, *_ = make(tmp_path, outcome="no_model", sent_events=sent)
    assert await ctl.apply_settings() == "no_model"
    assert errors_in(sent) == []  # the page says it itself


async def test_a_save_that_fails_at_once_reaches_the_page(tmp_path):
    ctl, *_ = make(tmp_path, outcome=RuntimeError("api down"))
    with pytest.raises(RuntimeError):
        await ctl.apply_settings()


@pytest.mark.parametrize("outcome, code", [("no_model", "stt_unavailable"), (RuntimeError("x"), "apply_failed")])
async def test_a_delayed_save_that_does_not_take_is_reported(tmp_path, outcome, code):
    sent: list[dict] = []
    ctl, session, *_ = make(tmp_path, outcome=outcome, sent_events=sent)
    session.agent_state = "speaking"
    assert await ctl.apply_settings() == "later"
    session.agent_state = "listening"
    await settle()
    assert errors_in(sent) == [code]


async def test_new_session_reports_a_recognizer_that_is_not_installed(tmp_path):
    sent: list[dict] = []
    ctl, *_ = make(tmp_path, outcome="no_model", sent_events=sent)
    assert await ctl.new_session() == "ok"
    assert errors_in(sent) == ["stt_unavailable"]

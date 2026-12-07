import asyncio

from nano.gate.pending import Gate, State

NOT_FOUND = "ไม่พบรายการที่รอยืนยันครับ"
EXPIRED = "รายการนี้หมดเวลายืนยันแล้วครับ"
DONE = "รายการนี้ดำเนินการไปแล้วครับ"


class Rig:
    def __init__(self, fail=False, gate_event=None):
        self.t = [0.0]
        self.calls = []
        self.fail = fail
        self.event = gate_event

        async def executor(action):
            self.calls.append(action)
            if self.event:
                await self.event.wait()
            if self.fail:
                raise RuntimeError("boom")
            return "ok-result"

        ids = iter(f"id{i}" for i in range(100))
        self.gate = Gate(executor, clock=lambda: self.t[0], new_id=lambda: next(ids))

    def propose(self, replied=True):
        a = self.gate.propose(server="s", tool="send_gmail_message", args={"a": 1},
                              summary_th="x", details={})
        if replied:
            self.gate.note_user_turn()  # models the user's answer after the readback
        return a


def test_write_never_executes_without_confirm():
    r = Rig()
    r.propose()
    assert r.calls == []
    assert r.gate.current.state == State.PENDING


async def test_confirm_executes_once_and_records():
    r = Rig()
    a = r.propose()
    out = await r.gate.confirm(a.id, decided_by="voice")
    assert out.ok and out.message_th == "เรียบร้อยแล้วครับ"
    assert r.calls == [a]
    assert a.state == State.DONE and a.decided_by == "voice" and a.result == "ok-result"
    assert r.gate.current is None


async def test_double_confirm_executes_once():
    r = Rig()
    a = r.propose()
    await r.gate.confirm(a.id, decided_by="voice")
    out = await r.gate.confirm(a.id, decided_by="ui")
    assert len(r.calls) == 1
    assert out.message_th == DONE and out.ok is False


async def test_concurrent_confirms_execute_once():
    ev = asyncio.Event()
    r = Rig(gate_event=ev)
    a = r.propose()
    t1 = asyncio.create_task(r.gate.confirm(a.id, decided_by="voice"))
    t2 = asyncio.create_task(r.gate.confirm(a.id, decided_by="ui"))
    await asyncio.sleep(0.01)
    ev.set()
    o1, o2 = await asyncio.gather(t1, t2)
    assert len(r.calls) == 1
    assert sorted([o1.ok, o2.ok]) == [False, True]
    assert DONE in (o1.message_th, o2.message_th)


async def test_expired_action_cannot_be_confirmed():
    r = Rig()
    a = r.propose()
    r.t[0] = 60.1
    out = await r.gate.confirm(a.id, decided_by="voice")
    assert out.message_th == EXPIRED and not out.ok
    assert a.state == State.CANCELLED and a.decided_by == "timeout"
    assert r.calls == []


def test_expire_due_cancels_and_notifies():
    r = Rig()
    seen = []
    r.gate.on_change(lambda a: seen.append(a.state))
    a = r.propose()
    r.t[0] = 61
    assert r.gate.expire_due() == [a]
    assert seen[-1] == State.CANCELLED
    assert r.gate.current is None


def test_current_expires_lazily():
    r = Rig()
    a = r.propose()
    r.t[0] = 61
    assert r.gate.current is None
    assert a.state == State.CANCELLED and a.decided_by == "timeout"


async def test_new_proposal_replaces_old():
    r = Rig()
    a = r.propose()
    b = r.propose()
    assert a.state == State.CANCELLED and a.decided_by == "replaced"
    assert r.gate.current is b
    out = await r.gate.confirm(a.id, decided_by="voice")
    assert out.message_th == NOT_FOUND and not out.ok
    assert r.calls == []


def test_cancel():
    r = Rig()
    a = r.propose()
    out = r.gate.cancel(a.id, decided_by="ui")
    assert out.message_th == "ยกเลิกแล้วครับ"
    assert a.state == State.CANCELLED and a.decided_by == "ui"
    assert r.calls == []


async def test_cancel_after_done_changes_nothing():
    r = Rig()
    a = r.propose()
    await r.gate.confirm(a.id, decided_by="voice")
    out = r.gate.cancel(a.id, decided_by="ui")
    assert out.message_th == DONE and not out.ok
    assert a.state == State.DONE


def test_cancel_unknown_and_cancel_current():
    r = Rig()
    assert r.gate.cancel("nope", decided_by="ui").message_th == NOT_FOUND
    r.gate.cancel_current(decided_by="new_session")  # no-op without pending
    a = r.propose()
    r.gate.cancel_current(decided_by="new_session")
    assert a.state == State.CANCELLED and a.decided_by == "new_session"


async def test_unknown_id():
    out = await Rig().gate.confirm("nope", decided_by="voice")
    assert out.message_th == NOT_FOUND and out.action is None and not out.ok


async def test_executor_failure_marks_failed():
    r = Rig(fail=True)
    a = r.propose()
    out = await r.gate.confirm(a.id, decided_by="voice")
    assert not out.ok and out.message_th == "ทำรายการไม่สำเร็จครับ"
    assert a.state == State.FAILED and a.error
    again = await r.gate.confirm(a.id, decided_by="voice")
    assert not again.ok and again.message_th == "ทำรายการไม่สำเร็จครับ" and len(r.calls) == 1


async def test_cancelled_executor_marks_failed_and_reraises():
    seen = []

    async def executor(action):
        raise asyncio.CancelledError

    gate = Gate(executor)
    gate.on_change(lambda a: seen.append(a.state))
    a = gate.propose(server="s", tool="send_gmail_message", args={}, summary_th="x", details={})
    gate.note_user_turn()
    try:
        await gate.confirm(a.id, decided_by="voice")
        raise AssertionError("CancelledError was swallowed")
    except asyncio.CancelledError:
        pass
    assert a.state == State.FAILED and a.error == "interrupted"
    assert seen[-1] == State.FAILED


async def test_on_change_sequence():
    r = Rig()
    seen = []
    r.gate.on_change(lambda a: seen.append(a.state))
    a = r.propose()
    await r.gate.confirm(a.id, decided_by="voice")
    assert seen == [State.PENDING, State.EXECUTING, State.DONE]


async def test_callback_exception_is_swallowed():
    r = Rig()

    def bad(_a):
        raise RuntimeError("cb")

    r.gate.on_change(bad)
    a = r.propose()
    out = await r.gate.confirm(a.id, decided_by="voice")
    assert out.ok


async def test_voice_confirm_in_same_user_turn_is_rejected():
    r = Rig()
    a = r.propose(replied=False)
    out = await r.gate.confirm(a.id, decided_by="voice")
    assert not out.ok and out.message_th == "ต้องให้ผู้ใช้ยืนยันก่อนครับ"
    assert r.calls == [] and a.state == State.PENDING and r.gate.current is a
    r.gate.note_user_turn()
    out = await r.gate.confirm(a.id, decided_by="voice")
    assert out.ok and len(r.calls) == 1


async def test_ui_confirm_needs_no_user_turn():
    r = Rig()
    a = r.propose(replied=False)
    out = await r.gate.confirm(a.id, decided_by="ui")
    assert out.ok and len(r.calls) == 1


def test_rejected_voice_confirm_does_not_notify():
    r = Rig()
    seen = []
    a = r.propose(replied=False)
    r.gate.on_change(lambda x: seen.append(x.state))
    asyncio.run(r.gate.confirm(a.id, decided_by="voice"))
    assert seen == []

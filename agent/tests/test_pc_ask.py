import asyncio
import json

import pytest

from nano.gate import Gate, State
from nano.mcp.eliciting import ElicitDecision, ElicitRequest
from nano.pc.ask import Asker
from nano.tools import route_executors
from nano.ui_events import UiEvents

YES = ElicitDecision("accept", {"ok": True})
NO = ElicitDecision("decline")


class Rig:
    def __init__(self):
        self.now, self.sent, self.spoken = 0.0, [], []
        executors = {}
        self.gate = Gate(route_executors(executors), clock=lambda: self.now)

        async def sink(text):
            self.sent.append(json.loads(text))

        async def email(action):
            return "sent"

        async def sleep(seconds):
            self.now += seconds
            await asyncio.sleep(0)

        def speak(text, still, heard):
            self.spoken.append(text)
            self.still, self.heard = still, heard

        self.asker = Asker(self.gate, UiEvents(sink, clock=lambda: self.now), speak=speak,
                           clock=lambda: self.now, sleep=sleep)
        executors |= {"pc_task": self.asker.execute, "google": email}

    def ask(self, message='กด "ลบ" ใน Spotify'):
        return asyncio.create_task(self.asker(ElicitRequest("pc", message, None)))

    async def shown(self, message='กด "ลบ" ใน Spotify'):
        for _ in range(500):
            if (a := self.gate.current) and a.summary_th == message:
                await asyncio.sleep(0)
                return a
            await asyncio.sleep(0)
        raise AssertionError("no question")

    def email(self):
        return self.gate.propose(server="google", tool="send", args={}, summary_th="ส่งอีเมล", details={})


@pytest.fixture
def rig():
    return Rig()


async def test_yes_accepts(rig):
    task = rig.ask()
    action = await rig.shown()
    assert rig.asker.waiting and (action.server, action.tool, action.args) == ("pc_task", "press", {})
    assert [e["type"] for e in rig.sent] == ["confirm"] and rig.sent[0]["action"]["summary"] == 'กด "ลบ" ใน Spotify'
    assert rig.spoken == ['กด "ลบ" ใน Spotify ให้ทำไหมครับ']
    outcome = await rig.gate.confirm(action.id, decided_by="ui")
    assert outcome.ok and action.result == "อนุญาตแล้ว งานกำลังทำต่อ"
    assert await task == YES and not rig.asker.waiting


async def test_no_and_silence_decline(rig):
    task = rig.ask()
    rig.gate.cancel((await rig.shown()).id, decided_by="ui")
    assert await task == NO
    task = rig.ask()
    await rig.shown()
    rig.now += 60
    rig.gate.expire_due()
    assert await task == NO


async def test_an_open_email_approval_is_not_replaced(rig):
    email = rig.email()
    task = rig.ask()
    for _ in range(20):
        await asyncio.sleep(0)
    assert email.state == State.PENDING and rig.gate.current is email and rig.spoken == []
    assert (await rig.gate.confirm(email.id, decided_by="ui")).ok
    await rig.gate.confirm((await rig.shown()).id, decided_by="ui")
    assert await task == YES


async def test_a_new_approval_ends_the_question_as_no(rig):
    task = rig.ask()
    await rig.shown()
    email = rig.email()
    assert await task == NO and rig.gate.current is email


async def test_an_old_yes_does_not_answer_a_new_question(rig):
    rig.gate.note_user_turn()
    task = rig.ask()
    action = await rig.shown()
    assert not (await rig.gate.confirm(action.id, decided_by="voice")).ok
    rig.heard()
    rig.gate.note_turn_began()
    rig.gate.note_user_turn()
    assert (await rig.gate.confirm(action.id, decided_by="voice")).ok
    assert await task == YES


@pytest.mark.parametrize("heard_while_speaking", [True, False])
async def test_a_yes_that_began_before_the_question_was_heard_does_not_answer_it(rig, heard_while_speaking):
    rig.gate.note_turn_began()  # "yes, send the email"
    task = rig.ask()
    action = await rig.shown()
    if heard_while_speaking:
        rig.heard()
    rig.gate.note_user_turn()
    assert not (await rig.gate.confirm(action.id, decided_by="voice")).ok and action.state == State.PENDING
    assert (await rig.gate.confirm(action.id, decided_by="ui")).ok  # the card names what it is for
    assert await task == YES


async def test_a_question_is_spoken_only_while_it_is_the_open_one(rig):
    task = rig.ask()
    first = await rig.shown()
    still = rig.still
    assert still()
    rig.gate.cancel(first.id, decided_by="ui")
    await task
    task = rig.ask()
    await rig.shown()
    assert not still() and rig.still()
    rig.asker.cancel()
    await task


async def test_cancel_closes_the_question(rig):
    task = rig.ask()
    action = await rig.shown()
    rig.asker.cancel()
    assert await task == NO and action.state == State.CANCELLED
    rig.email()
    task = rig.ask()
    await asyncio.sleep(0)
    rig.asker.cancel()  # while it waits its turn
    assert await task == NO and rig.gate.current.server == "google"
    rig.asker.cancel()  # nothing to cancel
    assert rig.gate.current.server == "google"


async def test_a_dropped_call_takes_its_question_away(rig):
    task = rig.ask()
    action = await rig.shown()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert action.state == State.CANCELLED and not rig.asker.waiting

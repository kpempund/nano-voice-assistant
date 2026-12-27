import asyncio

import pytest

from nano.announce import Announcer


class Session:
    def __init__(self):
        self.agent_state = "listening"
        self.said = []

    def generate_reply(self, **kw):
        self.said.append(kw)
        self.agent_state = "speaking"

    def say(self, text):
        self.said.append(text)


class Rig:
    def __init__(self):
        self.session, self.held, self.now = Session(), False, 0.0

        async def sleep(seconds):
            self.now += seconds
            await asyncio.sleep(0)

        self.out = Announcer(self.session, holding=lambda: self.held, clock=lambda: self.now, sleep=sleep)


@pytest.fixture
async def rig():
    r = Rig()
    yield r
    await r.out.aclose()


async def turns(n=20):
    for _ in range(n):
        await asyncio.sleep(0)


async def test_the_reply_may_not_use_tools(rig):
    rig.out.say("บอกว่าเสร็จ")
    await turns()
    assert rig.session.said == [{"instructions": "บอกว่าเสร็จ", "tool_choice": "none"}]


async def test_waits_until_you_let_go(rig):
    rig.held = True
    rig.out.say("x")
    await turns()
    assert rig.session.said == []
    rig.held = False
    await turns()
    assert len(rig.session.said) == 1


@pytest.mark.parametrize("state", ["speaking", "thinking"])
async def test_waits_while_nano_speaks(rig, state):
    rig.session.agent_state = state
    rig.out.say("one")
    rig.out.say("two")
    await turns()
    assert rig.session.said == []
    rig.session.agent_state = "listening"
    await turns()
    assert [s["instructions"] for s in rig.session.said] == ["one"]  # it speaks now; the second waits
    rig.session.agent_state = "listening"
    await turns()
    assert len(rig.session.said) == 2


async def test_gives_up_after_a_minute(rig):
    rig.held = True
    rig.out.say("x")
    await turns(1000)
    rig.held = False
    await turns()
    assert rig.session.said == [] and rig.now >= 60


async def test_a_question_that_was_answered_is_not_asked_aloud(rig):
    rig.held = open_ = True
    rig.out.speak("กด x ให้ทำไหมครับ", still=lambda: open_)
    rig.out.speak("อีกข้อ", still=lambda: True)
    await turns()
    rig.held = open_ = False
    await turns()
    assert rig.session.said == ["อีกข้อ"]


async def test_a_session_that_refuses_does_not_end_it(rig):
    ok = rig.session.generate_reply

    def broken(**kw):
        raise RuntimeError("closing")

    rig.session.generate_reply = broken
    rig.out.say("a")
    await turns()
    rig.session.generate_reply = ok
    rig.out.say("b")
    await turns()
    assert [s["instructions"] for s in rig.session.said] == ["b"]


async def test_tells_when_the_words_have_been_heard(rig):
    heard, over = [], asyncio.Event()

    class Speech:
        wait_for_playout = staticmethod(over.wait)

    rig.session.say = lambda text: Speech()
    rig.out.speak("ให้ทำไหมครับ", heard=lambda: heard.append(1))
    await turns()
    assert heard == []
    over.set()
    await turns()
    assert heard == [1]

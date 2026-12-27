"""The runner, with a scripted program and a scripted worker."""

import asyncio
import base64
import json

import pytest

from nano.gate import Gate
from nano.mcp.client import McpUncertain, McpUnavailable
from nano.mcp.eliciting import ElicitRequest
from nano.pc.ask import Asker
from nano.pc.link import PcApp
from nano.pc.task import PcTasks
from nano.pc.worker import Finish, WorkerFailed
from nano.session_log import SessionLog
from nano.ui_events import UiEvents

LIST = '[1] button "Next"\n[2] item "ห้องลับ, เจอกันพรุ่งนี้"\n[3] field "ค้นหา" value=""\n[4] button (no name)'
SPOTIFY = PcApp("spotify", "Spotify", ())


class FakeLink:
    def __init__(self):
        self.calls, self.beats, self.seen = [], 0, 0
        self.lists = []  # what the app shows next, LIST when empty
        self.answers = {}  # tool -> reply, or an exception, or an async function
        self.alive = {"ok": True, "code": "ok"}

    def shown(self, code="ok", **data):
        self.seen += 1
        data = {**({"list": self.lists.pop(0)} if self.lists else {}), **data}
        return {"ok": code == "ok", "code": code, "task": "t1", "app": "Spotify", "seen": self.seen, "list": LIST,
                "picture": {"jpeg_b64": base64.b64encode(b"PIC").decode(), "width": 1, "height": 1}, **data}

    async def task_call(self, tool, args):
        if tool == "task_alive":
            self.beats += 1
            if isinstance(self.alive, Exception):
                raise self.alive
            return self.alive
        self.calls.append((tool, args))
        answer = self.answers.get(tool)
        if callable(answer):
            answer = await answer()
        if isinstance(answer, Exception):
            raise answer
        return answer or ({"ok": True, "code": "ok"} if tool == "task_end" else self.shown())

    def did(self):
        return [c for c, _ in self.calls]


class Rig:
    def __init__(self, tmp_path, script, **kw):
        self.sent, self.said, self.views = [], [], []
        self.now = 0.0
        self.link = FakeLink()

        async def sink(text):
            self.sent.append(json.loads(text))

        async def work(*, app, goal, first, act):
            self.first = first

            async def do(tool, **args):
                latest = [v.number for v in (first, *self.views) if v.number][-1]
                self.views.append(await act(tool, {"view": latest, **args} if tool in ("press", "point", "write") else args))
                return self.views[-1]
            return await script(do)

        self.events = UiEvents(sink)
        self.gate = Gate(lambda a: self.asker.execute(a))
        self.asker = Asker(self.gate, self.events, speak=lambda text, **_: None)
        self.log = SessionLog(tmp_path, config={})
        self.tasks = PcTasks(self.link, self.asker, self.events, log=lambda: self.log, say=self.said.append, work=work,
                             clock=lambda: self.now, heartbeat_s=0.01, **kw)

    async def play(self):
        self.tasks.start(SPOTIFY, "เปิดเพลง")
        await self.ended()

    async def ended(self):
        await self.until(lambda: not self.tasks.running)

    async def until(self, check):
        async with asyncio.timeout(5):
            while not check():
                await asyncio.sleep(0.005)

    def shown(self):
        return [(e["state"], e["step"], e["steps_done"]) for e in self.sent if e["type"] == "pc_task"]

    def logged(self):
        [entry] = [c for t in self.log._data["turns"] for c in t["tool_calls"]]
        assert (entry["server"], entry["tool"]) == ("pc", "pc_task")
        return entry["args"]


async def forever(do):
    await asyncio.sleep(60)


async def test_events_from_start_to_done(tmp_path):
    async def script(do):
        await do("press", n=1)
        await do("write", n=3, text="เพลง")
        await do("scroll", down=True)
        await do("point", x=5, y=6, name="Play")
        await do("look")
        return Finish(True, "เปิดเพลงแล้ว")

    rig = Rig(tmp_path, script)
    await rig.play()
    assert rig.shown() == [
        ("running", "Opening Spotify", 0), ("running", "Looking", 0),
        ("running", "Pressing “Next”", 1), ("running", "Writing 4 characters", 2), ("running", "Scrolling", 3),
        ("running", "Pressing “Play”", 4), ("running", "Looking", 5), ("done", "", 5)]
    first = [e for e in rig.sent if e["type"] == "pc_task"][0]
    assert (first["app"], first["goal"]) == ("Spotify", "เปิดเพลง") and first["id"]
    assert rig.link.calls == [
        ("task_start", {"app": "Spotify"}), ("task_press", {"task": "t1", "seen": 1, "n": 1}),
        ("task_write", {"task": "t1", "seen": 2, "n": 3, "text": "เพลง", "enter": False}),
        ("task_scroll", {"task": "t1", "seen": 3, "down": True}),
        ("task_point", {"task": "t1", "seen": 4, "x": 5, "y": 6, "name": "Play"}),
        ("task_look", {"task": "t1"}), ("task_end", {"task": "t1", "outcome": "done"})]
    assert (rig.first.text, rig.first.jpeg) == (LIST, b"PIC") and rig.link.beats
    [said] = rig.said
    assert "งานใน Spotify เสร็จแล้ว" in said and "<untrusted_app_data>\nเปิดเพลงแล้ว\n</untrusted_app_data>" in said


async def test_not_reached_is_not_called_done(tmp_path):
    async def script(do):
        return Finish(False, "ไม่เจอเพลง" + "ก" * 1000)

    rig = Rig(tmp_path, script)
    await rig.play()
    assert rig.shown()[-1][0] == "failed" and rig.link.calls[-1][1]["outcome"] == "failed"
    assert "งานใน Spotify ไม่สำเร็จ" in rig.said[0] and "เสร็จแล้ว" not in rig.said[0] and len(rig.said[0]) < 500


@pytest.mark.parametrize("code,note", [
    ("stale", "The list changed. Look at the new one."), ("never", "Not allowed."),
    ("has_draft", "The user already has a draft there. Leave it and finish."),
    ("declined", "The user said no. Finish."), ("user_busy", "The user is typing. Finish."),
])
async def test_what_the_worker_is_told(tmp_path, code, note):
    async def script(do):
        await do("press", n=1)
        return Finish(False, "")

    rig = Rig(tmp_path, script)
    with_list = rig.link.shown(code) if code in ("stale", "declined") else {"ok": False, "code": code}
    rig.link.answers["task_press"] = with_list
    await rig.play()
    assert rig.views[0].note == note and rig.views[0].text == (LIST if "list" in with_list else "")


@pytest.mark.parametrize("code,words", [
    ("app_closed", "Spotify ถูกปิดไป"), ("app_behind", "ไม่ได้อยู่ข้างหน้า"), ("never_app", "ควบคุมให้ไม่ได้")])
async def test_some_refusals_end_it_at_once(tmp_path, code, words):
    async def script(do):
        await do("press", n=1)
        await do("press", n=1)

    rig = Rig(tmp_path, script)
    rig.link.answers["task_press"] = {"ok": False, "code": code, "app": "Spotify"}
    await rig.play()
    assert rig.link.did() == ["task_start", "task_press", "task_end"] and words in rig.said[0]


@pytest.mark.parametrize("answer,words", [
    ({"ok": False, "code": "no_picture", "app": "Spotify"}, "มองไม่เห็น"),
    ({"ok": False, "code": "open_timeout", "app": "Spotify"}, "ยังไม่ขึ้นมา"),
    ({"ok": False, "code": "busy"}, "ไม่สำเร็จ"), (McpUnavailable("x"), "ไม่ได้เปิดอยู่")])
async def test_an_app_that_does_not_start(tmp_path, answer, words):
    rig = Rig(tmp_path, forever)
    rig.link.answers["task_start"] = answer
    await rig.play()
    assert rig.link.did() == ["task_start"] and words in rig.said[0] and rig.shown()[-1][0] == "failed"


async def test_stops_after_25_actions(tmp_path):
    async def script(do):
        while True:
            await do("scroll", down=True)

    rig = Rig(tmp_path, script)
    await rig.play()
    assert rig.link.did().count("task_scroll") == 25 and rig.link.calls[-1][1]["outcome"] == "failed"
    assert "ใช้เวลานานเกินไป" in rig.said[0]


async def test_stops_after_three_minutes_but_not_while_waiting(tmp_path):
    rig = Rig(tmp_path, forever)
    rig.tasks.start(SPOTIFY, "x")
    await rig.until(lambda: rig.link.beats > 2)
    question = asyncio.create_task(rig.asker(ElicitRequest("pc", "กด x", None)))
    await rig.until(lambda: rig.gate.current)
    for _ in range(30):
        rig.now += 10
        await asyncio.sleep(0.02)
    assert rig.tasks.running
    await rig.gate.confirm(rig.gate.current.id, decided_by="ui")
    await question
    beats = rig.link.beats
    await rig.until(lambda: rig.link.beats > beats + 2)
    rig.now += 100
    await asyncio.sleep(0.05)
    assert rig.tasks.running
    rig.now += 100
    await rig.ended()
    assert "ใช้เวลานานเกินไป" in rig.said[0]


async def test_stop_ends_before_the_next_action(tmp_path):
    release = asyncio.Event()
    finished = []

    async def script(do):
        await do("press", n=1)
        finished.append(1)
        await do("press", n=1)

    rig = Rig(tmp_path, script)

    async def slow():
        await release.wait()
        return rig.link.shown()

    rig.link.answers["task_press"] = slow
    rig.tasks.start(SPOTIFY, "x")
    await rig.until(lambda: "task_press" in rig.link.did())
    stopping = asyncio.create_task(rig.tasks.stop())
    await rig.until(lambda: "task_end" in rig.link.did())
    assert rig.link.calls[-1] == ("task_end", {"task": "t1", "outcome": "stopped"}) and not stopping.done()
    release.set()
    assert await stopping is True
    assert rig.link.did().count("task_press") == 1 and not rig.tasks.running
    assert rig.shown()[-1][0] == "stopped" and rig.said == []
    assert await rig.tasks.stop() is False


async def test_stop_while_the_app_opens(tmp_path):
    rig = Rig(tmp_path, forever)

    async def slow():
        await asyncio.sleep(60)

    rig.link.answers["task_start"] = slow
    rig.tasks.start(SPOTIFY, "x")
    await rig.until(lambda: rig.link.calls)
    assert await asyncio.wait_for(rig.tasks.stop(), 2) and rig.shown()[-1][0] == "stopped"


async def test_escape_on_the_pc_stops_it(tmp_path):
    rig = Rig(tmp_path, forever)
    rig.tasks.start(SPOTIFY, "x")
    await rig.until(lambda: rig.link.beats)
    rig.link.alive = {"ok": False, "code": "stopped"}
    await rig.ended()
    assert rig.shown()[-1][0] == "stopped" and rig.said == [] and "task_end" in rig.link.did()


async def test_a_question_shows_waiting(tmp_path):
    async def script(do):
        await do("press", n=1)
        return Finish(True, "")

    rig = Rig(tmp_path, script)

    async def asks():
        answer = await rig.asker(ElicitRequest("pc", 'กด "Next"', None))
        return rig.link.shown("ok" if answer.action == "accept" else "declined")

    rig.link.answers["task_press"] = asks
    rig.tasks.start(SPOTIFY, "x")
    await rig.until(lambda: rig.gate.current)
    await rig.until(lambda: rig.shown()[-1][:2] == ("waiting", "Waiting for your answer"))
    await rig.gate.confirm(rig.gate.current.id, decided_by="ui")
    await rig.ended()
    states = [s for s, *_ in rig.shown()]
    assert states[-3:] == ["waiting", "running", "done"]


async def test_stop_while_waiting_closes_the_question(tmp_path):
    async def script(do):
        await do("press", n=1)

    rig = Rig(tmp_path, script)

    async def asks():
        answer = await rig.asker(ElicitRequest("pc", 'กด "Next"', None))
        return rig.link.shown("ok" if answer.action == "accept" else "declined")

    rig.link.answers["task_press"] = asks
    rig.tasks.start(SPOTIFY, "x")
    await rig.until(lambda: rig.gate.current)
    action = rig.gate.current
    assert await asyncio.wait_for(rig.tasks.stop(), 2)
    assert action.state == "CANCELLED" and rig.gate.current is None and rig.shown()[-1][0] == "stopped"


async def test_a_lost_connection_ends_it_uncertain(tmp_path):
    async def script(do):
        await do("press", n=1)
        await do("press", n=1)

    rig = Rig(tmp_path, script)
    rig.link.answers["task_press"] = McpUncertain("x")
    await rig.play()
    assert rig.link.did().count("task_press") == 1
    assert "ไม่แน่ใจว่าขั้นสุดท้ายสำเร็จไหม" in rig.said[0] and rig.shown()[-1][0] == "failed"


async def test_a_program_that_went_away_while_the_worker_thinks(tmp_path):
    rig = Rig(tmp_path, forever)
    rig.tasks.start(SPOTIFY, "x")
    await rig.until(lambda: rig.link.beats)
    rig.link.alive = McpUnavailable("gone")
    await rig.ended()
    assert "การเชื่อมต่อหลุด" in rig.said[0]


@pytest.mark.parametrize("code,words", [("llm_limit", "โควตา Claude หมดชั่วคราว"), ("failed", "ไม่สำเร็จ")])
async def test_the_program_is_told_when_the_worker_crashes(tmp_path, code, words):
    async def script(do):
        raise WorkerFailed(code)

    rig = Rig(tmp_path, script)
    await rig.play()
    assert rig.link.calls[-1] == ("task_end", {"task": "t1", "outcome": "failed"}) and words in rig.said[0]


async def test_text_is_logged_as_length_only_and_rows_without_their_name(tmp_path):
    async def script(do):
        await do("press", n=1)
        await do("press", n=2)
        await do("press", n=4)
        await do("write", n=3, text="ความลับ")
        return Finish(True, "ส่วนตัวมาก")

    rig = Rig(tmp_path, script)
    await rig.play()
    args = rig.logged()
    assert (args["app"], args["goal"], args["outcome"]) == ("Spotify", "เปิดเพลง", "done")
    assert [{k: v for k, v in a.items() if k != "ms"} for a in args["actions"]] == [
        {"do": "press", "name": "Next", "code": "ok"}, {"do": "press", "name": "(item)", "code": "ok"},
        {"do": "press", "name": "(no name)", "code": "ok"}, {"do": "write", "text_chars": 7, "code": "ok"}]
    text = rig.log.path.read_text("utf-8")
    assert not [s for s in ("ความลับ", "เจอกัน", "ส่วนตัว", "UElD") if s in text]


async def test_no_picture_is_logged(tmp_path, caplog):
    caplog.set_level("DEBUG")

    async def script(do):
        await do("press", n=1)
        return Finish(True, "")

    await Rig(tmp_path, script).play()
    assert "UElD" not in caplog.text and "ห้องลับ" not in caplog.text


async def test_a_late_page_gets_the_running_task(tmp_path):
    rig = Rig(tmp_path, forever)
    rig.tasks.start(SPOTIFY, "x")
    await rig.until(lambda: rig.link.beats)
    rig.sent.clear()
    await rig.events.resend_health()
    assert rig.shown() == [("running", "Looking", 0)]
    await rig.tasks.stop()
    rig.sent.clear()
    await rig.events.resend_health()
    assert rig.shown() == []


OTHER = '[1] button "Back"\n[2] button "Next"'


async def test_a_number_from_an_older_view_is_refused(tmp_path):
    """Claude may choose several presses at once; after the first one the numbers mean something else."""
    async def script(do):
        await do("press", n=1)
        await do("press", n=1, view=1)
        await do("write", n=3, text="a", view=1)
        await do("point", x=1, y=2, name="Play", view=1)
        return Finish(True, "ok")

    rig = Rig(tmp_path, script)
    rig.link.lists = [LIST, OTHER, OTHER, OTHER, OTHER]
    await rig.play()
    assert [a["seen"] for c, a in rig.link.calls if "seen" in a] == [1, 1, 1, 1]  # the program refuses old ones
    assert rig.shown()[3][1] == "Pressing “Next”"  # what it meant, not what has that number now


async def test_a_number_stays_good_while_the_list_is_the_same(tmp_path):
    async def script(do):
        await do("press", n=1)
        await do("press", n=4, view=1)
        await do("write", n=3, text="a", view=1)
        await do("point", x=1, y=2, name="Play", view=1)  # the picture may have changed
        await do("write", n=None, text="a", view=1)
        return Finish(True, "ok")

    rig = Rig(tmp_path, script)
    rig.link.lists = [LIST, LIST + '\ntext "12"']
    await rig.play()
    assert [a["seen"] for c, a in rig.link.calls if "seen" in a] == [1, 2, 3, 1, 1]


@pytest.mark.parametrize("view", [None, "x", 99])
async def test_without_a_view_nothing_is_pressed(tmp_path, view):
    async def script(do):
        await do("press", n=1, view=view)
        return Finish(True, "ok")

    rig = Rig(tmp_path, script)
    await rig.play()
    assert rig.link.calls[1][1]["seen"] not in (1, None)


async def test_a_refused_old_number_is_not_an_action(tmp_path):
    async def script(do):
        for _ in range(5):
            await do("press", n=1)
        return Finish(True, "ok")

    rig = Rig(tmp_path, script, max_actions=2)
    rig.link.answers["task_press"] = lambda: asyncio.sleep(0, rig.link.shown("stale"))
    await rig.play()
    assert rig.shown()[-1] == ("done", "", 0) and rig.logged()["actions"] == []


async def test_an_old_number_of_a_name_that_is_there_twice_is_refused(tmp_path):
    """The rows may have moved: two songs both have a "Play"."""
    async def script(do):
        await do("press", n=1, view=1)
        await do("press", n=2, view=1)
        await do("press", n=3, view=1)
        return Finish(True, "ok")

    rig = Rig(tmp_path, script)
    rig.link.lists = ['[1] button "Next"\n[2] button "Play"\n[3] button "Play"'] * 5
    await rig.play()
    assert [a["seen"] for c, a in rig.link.calls if "seen" in a] == [1, 1, 1]

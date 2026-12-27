import asyncio
import json
import time

import httpx2 as httpx
import pytest
from mcp.types import ElicitResult

from pc_control.result import refused


class You:
    """Answers the questions the program asks."""

    def __init__(self, *answers, after=None):
        self.answers, self.after = list(answers), after
        self.asked = []

    async def __call__(self, context, params):
        self.asked.append(params.message)
        if self.after:
            await self.after.wait()
        answer = self.answers.pop(0) if self.answers else "decline"
        return ElicitResult(action=answer, content={"ok": True} if answer == "accept" else None)


async def call(session, tool, **args):
    return json.loads((await session.call_tool(tool, args)).content[0].text)


PRESS = {"task": "t1", "seen": 1}


async def test_press_asks_and_presses_after_yes(open_session, fake_task):
    you = You("accept", "accept")
    async with open_session(you) as s:
        assert (await call(s, "task_press", **PRESS, n=2))["ok"]
        assert (await call(s, "task_press", **PRESS, n=6))["ok"]
        assert (await call(s, "task_press", **PRESS, n=1))["ok"]
    assert you.asked == ['กด "ลบ" ใน Spotify', "กดปุ่มที่ไม่มีชื่อใน Spotify"]
    assert fake_task.calls == [("waiting",), ("press", 2), ("waiting",), ("press", 6), ("press", 1)]


@pytest.mark.parametrize("answer", ["decline", "cancel"])
async def test_no_means_not_pressed(open_session, fake_task, answer):
    async with open_session(You(answer)) as s:
        r = await call(s, "task_press", **PRESS, n=2)
    assert (r["ok"], r["code"]) == (False, "declined") and r["list"] and r["seen"] == 2
    assert ("press", 2) not in fake_task.calls


async def test_a_client_that_cannot_answer_is_a_no(open_session, fake_task):
    async with open_session() as s:
        assert (await call(s, "task_press", **PRESS, n=2))["code"] == "declined"
    assert ("press", 2) not in fake_task.calls


async def test_never_does_not_ask(open_session, fake_task):
    you = You("accept")
    async with open_session(you) as s:
        assert (await call(s, "task_press", **PRESS, n=3))["code"] == "never"
    assert you.asked == [] and fake_task.calls == []


async def test_other_calls_work_while_a_press_waits_for_an_answer(open_session, fake_task, fake_actions):
    answer = asyncio.Event()
    you = You("accept", after=answer)
    async with open_session(you) as s, open_session() as other:
        press = asyncio.create_task(call(s, "task_press", **PRESS, n=2))
        while not you.asked:
            await asyncio.sleep(0.02)
        started = time.monotonic()
        assert (await call(other, "task_alive", task="t1"))["ok"]
        assert (await call(other, "media", command="pause"))["ok"]
        assert (await call(other, "open_app", app="line"))["ok"]
        assert time.monotonic() - started < 2 and not press.done()
        answer.set()
        assert (await press)["ok"]


async def test_alive_answers_while_an_action_runs(open_session, fake_task):
    slow = fake_task.press
    fake_task.press = lambda *a: time.sleep(1.5) or slow(*a)
    async with open_session() as s, open_session() as other:
        press = asyncio.create_task(call(s, "task_press", **PRESS, n=1))
        await asyncio.sleep(0.3)
        assert (await call(other, "task_alive", task="t1"))["ok"] and not press.done()
        assert (await call(other, "task_end", task="t1", outcome="stopped"))["ok"] and not press.done()
        await press


async def test_pointing_asks_once(open_session, fake_task):
    you = You("accept", "accept")
    async with open_session(you) as s:
        assert (await call(s, "task_point", **PRESS, x=5, y=6, name="OK"))["ok"]
        assert (await call(s, "task_point", **PRESS, x=5, y=7, name="Next"))["ok"]
        assert (await call(s, "task_point", **PRESS, x=5, y=8, name="Delete"))["ok"]
    assert you.asked == ["Docker Desktop ไม่บอกชื่อปุ่ม ให้ Nano กดตามภาพไหม แอปจะอยู่ข้างหน้าจนเสร็จ",
                         'กด "Delete" ใน Docker Desktop']


async def test_a_risky_first_point_asks_twice(open_session, fake_task):
    you = You("accept", "decline")
    async with open_session(you) as s:
        assert (await call(s, "task_point", **PRESS, x=5, y=8, name="Delete"))["code"] == "declined"
    assert len(you.asked) == 2 and not [c for c in fake_task.calls if c[0] == "point"]


async def test_writing_asks_where_needed(open_session, fake_task):
    you = You("accept", "accept", "accept")
    async with open_session(you) as s:
        assert (await call(s, "task_write", **PRESS, n=4, text="x", enter=True))["ok"]
        assert (await call(s, "task_write", **PRESS, n=5, text="x", enter=True))["ok"]
        assert (await call(s, "task_write", **PRESS, n=5, text="over", enter=False))["ok"]
        assert (await call(s, "task_write", **PRESS, n=5, text="over", enter=True))["ok"]
        assert (await call(s, "task_write", **PRESS, n=None, text="x", enter=False))["ok"]
    assert you.asked == ['กด Enter ใน "Title"', 'แทนที่ข้อความเดิมใน "Title"', 'แทนที่ข้อความเดิมแล้วกด Enter ใน "Title"']
    assert fake_task.calls[-1] == ("write", None, "x", False)


async def test_a_picture_comes_with_the_list(open_session):
    async with open_session() as s:
        r = await call(s, "task_start", app="spotify")
        assert (r["task"], r["list"], r["picture"]["jpeg_b64"]) == ("t1", "[1] button", "eA==")
        assert (await call(s, "task_look", task="t1"))["picture"]
        assert (await call(s, "task_scroll", **PRESS, down=True))["picture"]


async def test_giving_up_on_a_call_stops_the_task(open_session, fake_task):
    fake_task.press = lambda *a: fake_task.stop.wait(5) and fake_task.look("t1")
    async with open_session() as s:
        press = asyncio.create_task(call(s, "task_press", **PRESS, n=1))
        await asyncio.sleep(0.3)
        press.cancel()
        assert await asyncio.to_thread(fake_task.stop.wait, 3)


async def test_task_tools_need_the_token(base_url):
    async with httpx.AsyncClient() as http:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "task_start", "arguments": {"app": "line"}}}
        assert (await http.post(f"{base_url}/mcp", json=body)).status_code == 401


async def test_the_log_never_contains_text_or_pictures(open_session, caplog):
    caplog.set_level("DEBUG")
    async with open_session() as s:
        await call(s, "task_write", **PRESS, n=4, text="ความลับ", enter=False)
    assert "ความลับ" not in caplog.text and "eA==" not in caplog.text


async def test_a_task_that_waits_for_its_app_does_not_hold_up_other_commands(open_session, fake_task):
    press, behind = fake_task.press, [True]
    fake_task.press = lambda *a: refused("app_behind", app="Docker Desktop", wait=True) if behind[0] else press(*a)
    async with open_session() as s, open_session() as other:
        waiting = asyncio.create_task(call(s, "task_press", **PRESS, n=1))
        await asyncio.sleep(0.5)
        started = time.monotonic()
        assert (await call(other, "open_app", app="line"))["ok"]
        assert time.monotonic() - started < 1 and not waiting.done()
        behind[0] = False
        assert (await waiting)["ok"]


async def test_giving_up_while_it_waits_stops_the_task(open_session, fake_task):
    fake_task.press = lambda *a: refused("app_behind", wait=True)
    async with open_session() as s:
        press = asyncio.create_task(call(s, "task_press", **PRESS, n=1))
        await asyncio.sleep(0.5)
        press.cancel()
        assert await asyncio.to_thread(fake_task.stop.wait, 3)

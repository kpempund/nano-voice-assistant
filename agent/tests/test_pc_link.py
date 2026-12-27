import asyncio
import json
import socket
import threading
import time

import pytest
import uvicorn

from nano.mcp.client import McpUncertain, McpUnavailable
from nano.mcp.eliciting import ElicitDecision
from nano.pc.link import PcLink
from nano.ui_events import UiEvents
from tests.fakes.pc_control_server import FakePc

TOKEN = "s3cret" * 8


class Host:
    """Starts and stops the fake program on one fixed port, like the real one."""

    def __init__(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self.pc = FakePc(TOKEN)
        self._server = self._thread = None

    def start(self):
        self._server = uvicorn.Server(uvicorn.Config(
            self.pc.build_app(), host="127.0.0.1", port=self.port, log_level="error", timeout_graceful_shutdown=0))
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        while not self._server.started:
            time.sleep(0.01)

    def stop(self):
        if self._server:
            self._server.should_exit = True
            self._server.force_exit = True
            self._thread.join(5)


@pytest.fixture
def host():
    h = Host()
    yield h
    h.stop()


@pytest.fixture
def sent():
    return []


@pytest.fixture
def events(sent):
    async def sink(text):
        sent.append(json.loads(text))

    return UiEvents(sink)


@pytest.fixture
async def link(host, events):
    link = PcLink(host.url, TOKEN, events)
    yield link
    await link.aclose()


async def eventually(check, seconds=5):
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.02)


async def test_refresh_reads_the_apps_and_reports_health(host, link, events):
    host.start()
    assert await link.refresh() is True
    assert [(a.id, a.name, a.thai) for a in link.apps] == [
        ("spotify", "Spotify", ("สปอติฟาย",)), ("chrome", "Chrome", ("โครม",))]
    assert events.last_health["pc"] == {"component": "pc", "ok": True, "detail": ""}


async def test_a_program_started_later_is_picked_up(host, link, events):
    assert await link.refresh() is False
    assert events.last_health["pc"]["ok"] is False
    task = asyncio.create_task(link.watch(interval_s=0.05))
    host.start()
    await eventually(lambda: events.last_health["pc"]["ok"])
    assert (await link.call("media", {"command": "pause"}))["ok"]
    task.cancel()


async def test_a_restarted_program_is_picked_up(host, link, events):
    host.start()
    await link.refresh()
    host.stop()
    assert await link.refresh() is False
    host.start()
    assert await link.refresh() is True
    assert (await link.call("media", {"command": "pause"}))["ok"]
    assert host.pc.calls == [("media", {"command": "pause"})]


async def test_health_is_sent_only_when_it_changes(host, link, sent):
    host.start()
    for _ in range(3):
        await link.refresh()
    host.stop()
    for _ in range(2):
        await link.refresh()
    assert [e["ok"] for e in sent if e["type"] == "health"] == [True, False]


async def test_a_wrong_token_is_offline_and_not_in_the_log(host, events, caplog):
    caplog.set_level("DEBUG")
    host.start()
    link = PcLink(host.url, "wr0ng" * 8, events)
    assert await link.refresh() is False
    await link.aclose()
    assert "wr0ng" not in caplog.text
    assert "wr0ng" not in json.dumps(events.last_health)


async def test_a_lost_connection_is_uncertain_and_not_repeated(host, link):
    host.start()
    await link.refresh()

    async def die():
        host._server.should_exit = host._server.force_exit = True
        await asyncio.sleep(5)  # it never gets to answer

    host.pc.on_call = die
    with pytest.raises(McpUncertain):
        await asyncio.wait_for(link.call("media", {"command": "next"}), 15)
    assert host.pc.calls == [("media", {"command": "next"})]


async def test_offline_before_sending_is_plain_unavailable(link):
    with pytest.raises(McpUnavailable) as exc:
        await link.call("media", {"command": "pause"})
    assert not isinstance(exc.value, McpUncertain)


async def test_a_program_that_was_stopped_is_off_not_uncertain(host, link):
    host.start()
    await link.refresh()
    host.stop()
    started = time.monotonic()
    with pytest.raises(McpUnavailable) as exc:
        await link.call("media", {"command": "pause"})
    assert not isinstance(exc.value, McpUncertain)
    assert time.monotonic() - started < 3


async def test_a_command_right_after_a_restart_works(host, link):
    host.start()
    await link.refresh()
    host.stop()
    host.start()
    assert (await link.call("media", {"command": "pause"}))["ok"]
    assert host.pc.calls == [("media", {"command": "pause"})]


async def test_a_task_question_reaches_the_handler(host, link):
    host.start()
    await link.refresh()
    asked, answers = [], [ElicitDecision("accept", {"ok": True}), ElicitDecision("decline")]

    async def on_ask(request):
        asked.append(request.message)
        return answers.pop(0)

    link.on_ask = on_ask
    press = {"task": "t", "seen": 1, "n": 2}
    assert (await link.task_call("task_press", press))["ok"]
    assert (await link.task_call("task_press", press))["code"] == "declined"
    assert asked == ['กด "2"', 'กด "2"'] and host.pc.calls == [("task_press", {"n": 2})]


async def test_nobody_to_ask_is_a_no(host, link):
    host.start()
    await link.refresh()
    assert (await link.task_call("task_press", {"task": "t", "seen": 1, "n": 2}))["code"] == "declined"


async def test_task_connection_waits_longer_than_a_question_and_sound_still_works(host, link):
    assert link._tasks._timeout_s > 120 > link._client._timeout_s
    host.start()
    await link.refresh()
    answer = asyncio.Event()

    async def on_ask(request):
        await answer.wait()
        return ElicitDecision("accept", {"ok": True})

    link.on_ask = on_ask
    press = asyncio.create_task(link.task_call("task_press", {"task": "t", "seen": 1, "n": 2}))
    await asyncio.sleep(0.3)
    assert (await link.task_call("task_alive", {"task": "t"}))["ok"]
    assert (await link.call("media", {"command": "pause"}))["ok"] and not press.done()
    answer.set()
    assert (await press)["ok"]


async def test_a_lost_task_connection_is_not_replayed(host, link):
    host.start()
    await link.refresh()

    async def die():
        host._server.should_exit = host._server.force_exit = True
        await asyncio.sleep(5)

    host.pc.on_call = die
    with pytest.raises(McpUncertain):
        await asyncio.wait_for(link.task_call("task_start", {"app": "x"}), 15)
    assert len(host.pc.calls) == 1


async def test_a_task_while_the_program_is_off(link):
    with pytest.raises(McpUnavailable) as exc:
        await link.task_call("task_start", {"app": "x"})
    assert not isinstance(exc.value, McpUncertain)

import re
import socket
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2 as httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from pc_control import allowed
from pc_control.apps import load_apps
from pc_control.result import Result, refused
from pc_control.server import build_app

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "t" * 40


class FakeActions:
    def __init__(self):
        self.calls = []
        self.error = None
        self.cancelled = threading.Event()
        self.block = None  # threading.Event an action waits on
        self.blocks = None  # only this action, or every one

    def _do(self, *call):
        self.calls.append(call)
        if self.error:
            raise self.error
        if self.block and self.blocks in (None, call[0]):
            self.block.wait(5)
        return Result(True)

    def find_app(self, app, use):
        return self._do("find_app", app, use)

    def allow_app(self, app_id, use):
        return self._do("allow_app", app_id, use)

    def open_app(self, app):
        return self._do("open_app", app)

    def media(self, command):
        return self._do("media", command)

    def volume(self, command, level=None):
        return self._do("volume", command, level)

    def type_text(self, app, text):
        return self._do("type_text", app, text)

    def cancel(self):
        self.cancelled.set()
        if self.block:
            self.block.set()


@pytest.fixture(autouse=True)
def the_test_app_is_no_terminal(request, monkeypatch):
    """The test app is a window made by PowerShell, which Nano may otherwise never touch."""
    if request.node.get_closest_marker("desktop"):
        monkeypatch.setattr(allowed, "_NEVER_PROGRAMS", frozenset())
        monkeypatch.setattr(allowed, "_NEVER_NAMES", re.compile("$^"))


@pytest.fixture
def fake_actions():
    return FakeActions()


class FakeTask:
    """Item 1 is harmless, 2 asks, 3 is never pressed. Fields: 4 a search, 5 needs a yes."""

    def __init__(self):
        self.stop = threading.Event()
        self.calls = []
        self.points = False
        self.seen = 1

    def _shown(self, code="ok", **data):
        self.seen += 1
        return Result(code == "ok", code, {"seen": self.seen, "list": "[1] button", "picture": {"jpeg_b64": "eA=="}, **data})

    def start(self, app):
        self.calls.append(("start", app))
        return self._shown(task="t1", app="Spotify")

    def look(self, task):
        return self._shown()

    def check_press(self, task, seen, n):
        return {2: refused("ask", app="Spotify", name="ลบ"), 3: refused("never"),
                6: refused("ask", app="Spotify", name="")}.get(n, Result(True))

    def press(self, task, seen, n):
        self.calls.append(("press", n))
        return self._shown()

    def check_point(self, task, seen, x, y, name):
        if not self.points:
            return refused("ask_points", app="Docker Desktop")
        return refused("ask", app="Docker Desktop", name=name) if name == "Delete" else Result(True)

    def point(self, task, seen, x, y, name):
        self.calls.append(("point", x, y, name))
        return self._shown()

    def allow_points(self, task):
        self.calls.append(("allow_points",))
        self.points = True

    def check_write(self, task, seen, n, text, enter):
        return refused("ask", app="Notes", name="Title", enter=enter, replace=text == "over") if n == 5 else Result(True)

    def write(self, task, seen, n, text, enter):
        self.calls.append(("write", n, text, enter))
        return self._shown()

    def scroll(self, task, seen, down):
        self.calls.append(("scroll", down))
        return self._shown()

    def waiting(self, task):
        self.calls.append(("waiting",))

    def end(self, task, outcome):
        self.calls.append(("end", outcome))
        return Result(True)

    def alive(self, task):
        return Result(True)


@pytest.fixture
def fake_task():
    return FakeTask()


@pytest.fixture
def base_url(fake_actions, fake_task):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = build_app(fake_actions, apps=load_apps(ROOT / "apps.yaml"), token=TOKEN, port=port, task=fake_task)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def open_session(base_url):
    # A context manager, not a yielding fixture: anyio scopes must close in the task that opened them.
    @asynccontextmanager
    async def opener(on_elicit=None):
        async with (
            httpx.AsyncClient(headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10) as http,
            streamable_http_client(f"{base_url}/mcp", http_client=http) as streams,
            ClientSession(streams[0], streams[1], elicitation_callback=on_elicit) as session,
        ):
            await session.initialize()
            yield session

    return opener

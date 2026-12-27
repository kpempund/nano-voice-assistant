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
from pc_control.result import Result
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


@pytest.fixture
def base_url(fake_actions):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = build_app(fake_actions, apps=load_apps(ROOT / "apps.yaml"), token=TOKEN, port=port)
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
    async def opener():
        async with (
            httpx.AsyncClient(headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10) as http,
            streamable_http_client(f"{base_url}/mcp", http_client=http) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            yield session

    return opener

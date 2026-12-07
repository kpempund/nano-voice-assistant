import socket
import threading
import time

import pytest
import uvicorn
from livekit.agents.llm import ToolError

from nano.mcp.client import McpClient, McpUnavailable
from nano.mcp.config import McpServerConfig
from tests.fakes import workspace_mcp_server as fake

TOOLS = {
    "get_events": "calendar", "query_freebusy": "calendar", "manage_event": "calendar",
    "search_gmail_messages": "mail", "get_gmail_message_content": "mail",
    "get_gmail_messages_content_batch": "mail", "get_gmail_thread_content": "mail",
    "draft_gmail_message": "mail", "send_gmail_message": "mail", "search_contacts": "contacts",
}


def make_cfg(url: str) -> McpServerConfig:
    return McpServerConfig(
        name="google", url=url, tools=dict(TOOLS),
        write_tools=frozenset({"manage_event", "draft_gmail_message", "send_gmail_message"}),
        result_max_chars={"mail": 2000, "calendar": 1500, "contacts": 600},
        ui_cards={"get_events": "events", "search_gmail_messages": "emails"},
    )


@pytest.fixture
async def client(serve_app):
    c = McpClient(make_cfg(serve_app(fake.build_app)), timeout_s=5)
    await c.connect()
    yield c
    await c.aclose()


async def test_connect_lists_available_tools(client):
    assert client.healthy is True
    assert client.available_tools() == [
        "get_events", "manage_event", "search_gmail_messages", "send_gmail_message",
        "search_contacts",
    ]
    desc, schema = client.describe("manage_event")
    assert "action" in schema["properties"]


async def test_call_returns_text(client):
    assert "Team sync" in await client.call("get_events", {})


async def test_error_result_raises_tool_error(client):
    with pytest.raises(ToolError, match="ACTION REQUIRED"):
        await client.call("search_contacts", {"query": "AUTH"})


async def test_connect_failure_marks_unhealthy():
    c = McpClient(make_cfg("http://127.0.0.1:1/mcp"), timeout_s=2)
    with pytest.raises(McpUnavailable):
        await c.connect()
    assert c.healthy is False
    assert c.last_error
    assert c.available_tools() == []


class _Server:
    """A fake workspace-mcp on a port the test controls, so it can be stopped and restarted."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.url = f"http://127.0.0.1:{port}/mcp"
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._server = uvicorn.Server(
            uvicorn.Config(fake.build_app(), host="127.0.0.1", port=self.port, log_level="warning")
        )
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            assert time.monotonic() < deadline, "fake MCP server did not start"
            time.sleep(0.02)

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
            self._server.force_exit = True
            self._thread.join(timeout=10)
            self._server = None


@pytest.fixture
def restartable():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = _Server(port)
    server.start()
    yield server
    server.stop()


async def test_recovers_after_server_restart_on_same_port(restartable):
    c = McpClient(make_cfg(restartable.url), timeout_s=3)
    await c.connect()
    try:
        assert "Team sync" in await c.call("get_events", {})
        restartable.stop()
        with pytest.raises(McpUnavailable):
            await c.call("get_events", {})
        with pytest.raises(McpUnavailable):  # still down: tries again, still unavailable
            await c.call("get_events", {})
        restartable.start()
        assert "Team sync" in await c.call("get_events", {})
        assert c.healthy is True
    finally:
        await c.aclose()


async def test_write_tool_is_not_replayed_after_transport_failure(restartable):
    c = McpClient(make_cfg(restartable.url), timeout_s=3)
    await c.connect()
    try:
        restartable.stop()
        restartable.start()  # stale session: the first attempt fails at the transport
        fake.CALLS.clear()
        with pytest.raises(McpUnavailable):
            await c.call("send_gmail_message", {"to": "a@example.com", "subject": "s", "body": "b"})
        sends = [call for call in fake.CALLS if call[0] == "send_gmail_message"]
        assert len(sends) <= 1
    finally:
        await c.aclose()

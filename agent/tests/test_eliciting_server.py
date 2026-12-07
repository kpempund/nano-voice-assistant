import asyncio
import socket
import threading
import time

import pytest
import uvicorn
from livekit.agents.llm.mcp import MCPToolset
from livekit.agents.llm.tool_context import get_raw_function_info

from nano.mcp.eliciting import ElicitDecision, ElicitingMCPServerHTTP
from tests.fakes.elicit_mcp_server import build_app


@pytest.fixture
def fake_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(build_app(), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "fake MCP server did not start"
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        thread.join(timeout=5)


async def call(server, name, args):
    ts = await MCPToolset(id="t", mcp_server=server).setup()
    tool = next(t for t in ts.tools if get_raw_function_info(t).name == name)
    try:
        return await tool(raw_arguments=args)
    finally:
        await ts.aclose()


async def test_accept_runs_tool(fake_url):
    seen = []

    async def handler(req):
        seen.append(req)
        return ElicitDecision("accept", {"confirm": True})

    out = await call(
        ElicitingMCPServerHTTP(fake_url, server_id="fake", on_elicit=handler),
        "send_message",
        {"to": "a@b.com", "body": "hi"},
    )
    assert "sent" in str(out) and "not sent" not in str(out)
    assert seen[0].server_id == "fake" and seen[0].message == "Send email to a@b.com?"


async def test_decline_does_not_run(fake_url):
    async def handler(req):
        return ElicitDecision("decline")

    out = await call(
        ElicitingMCPServerHTTP(fake_url, server_id="fake", on_elicit=handler),
        "send_message",
        {"to": "a@b.com", "body": "hi"},
    )
    assert "not sent: decline" in str(out)


async def test_handler_timeout_cancels(fake_url):
    async def handler(req):
        await asyncio.sleep(5)
        return ElicitDecision("accept", {"confirm": True})

    srv = ElicitingMCPServerHTTP(
        fake_url,
        server_id="fake",
        on_elicit=handler,
        elicit_timeout=0.2,
        client_session_timeout_seconds=5,
    )
    assert "not sent: cancel" in str(
        await call(srv, "send_message", {"to": "a@b.com", "body": "hi"})
    )


async def test_tools_without_elicitation_unaffected(fake_url):
    calls: list = []

    async def handler(req):
        calls.append(req)  # the client swallows handler exceptions, so record instead of raising
        return None

    assert "pong" in str(
        await call(ElicitingMCPServerHTTP(fake_url, server_id="fake", on_elicit=handler), "ping", {})
    )
    assert calls == []

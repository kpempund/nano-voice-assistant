import pytest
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

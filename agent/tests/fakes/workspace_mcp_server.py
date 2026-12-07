"""Fake workspace-mcp (streamable HTTP): real tool/argument names, synthetic fixture results."""

from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "mcp"

mcp = MCPServer("fake-workspace")
CALLS: list[tuple[str, dict]] = []


def _fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@mcp.tool()
def get_events(
    user_google_email: str | None = None,
    calendar_id: str | None = None,
    time_min: str | None = None,
    time_max: str | None = None,
    max_results: int | None = None,
    query: str | None = None,
) -> str:
    CALLS.append(("get_events", dict(time_min=time_min, time_max=time_max, query=query)))
    return _fixture("events.txt")


@mcp.tool()
def search_gmail_messages(
    query: str,
    user_google_email: str | None = None,
    page_size: int | None = None,
    include_headers: bool | None = None,
) -> str:
    CALLS.append(("search_gmail_messages", dict(query=query, include_headers=include_headers)))
    return _fixture("emails.txt")


@mcp.tool()
def search_contacts(
    query: str, user_google_email: str | None = None, page_size: int | None = None
) -> str:
    CALLS.append(("search_contacts", dict(query=query)))
    if query == "AUTH":
        raise ToolError(_fixture("auth_required.txt"))
    return "Contact: Somchai Example <somchai@example.com>"


@mcp.tool()
def send_gmail_message(
    to: str | None = None,
    subject: str | None = None,
    body: str | None = None,
    user_google_email: str | None = None,
    thread_id: str | None = None,
    cc: str | None = None,
) -> str:
    CALLS.append(("send_gmail_message", dict(to=to, subject=subject, body=body)))
    return f"Email sent to {to}! Message ID: msg-sent-1"


@mcp.tool()
def manage_event(
    action: str,
    user_google_email: str | None = None,
    summary: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    event_id: str | None = None,
    attendees: list[str] | None = None,
    send_updates: str | None = None,
    timezone: str | None = None,
) -> str:
    CALLS.append(("manage_event", dict(action=action, summary=summary, event_id=event_id)))
    return f"Event {action} ok: {summary}"


def build_app():
    return mcp.streamable_http_app()

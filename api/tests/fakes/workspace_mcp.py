"""Fake workspace-mcp ASGI app for tests."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("fake-workspace")
AUTHORIZED = False
EVENTS_TEXT = "Events: none"
CALLS: list[tuple[str, dict]] = []


@mcp.tool()
def list_calendars(user_google_email: str = "") -> str:
    CALLS.append(("list_calendars", {"user_google_email": user_google_email}))
    if AUTHORIZED:
        return "Successfully listed 1 calendars"
    return (
        "**ACTION REQUIRED: Google Authentication Needed for Google Calendar "
        "for 'user@example.com'**\n"
        "Authorization URL: https://accounts.google.com/o/oauth2/auth?client_id=x&state=y"
    )


@mcp.tool()
def get_events(
    user_google_email: str | None = None,
    time_min: str | None = None,
    time_max: str | None = None,
    max_results: int = 25,
) -> str:
    CALLS.append(("get_events", {"user_google_email": user_google_email}))
    return EVENTS_TEXT


@mcp.tool()
def search_contacts(query: str = "", user_google_email: str | None = None) -> str:
    CALLS.append(("search_contacts", {"query": query, "user_google_email": user_google_email}))
    return "Contacts: none"


def build_app():
    return mcp.streamable_http_app()

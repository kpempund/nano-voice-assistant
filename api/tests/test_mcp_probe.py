import socket
import time

import pytest

from nano_api.mcp_probe import ProbeError, call_tool_text, list_tool_names
from tests.fakes import workspace_mcp as fake_mcp


def _unused_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_list_tool_names(serve_app):
    url = serve_app(fake_mcp.build_app)
    names = await list_tool_names(url)
    assert set(names) == {"list_calendars", "get_events", "search_contacts"}


async def test_call_tool_text(serve_app, monkeypatch):
    monkeypatch.setattr(fake_mcp, "AUTHORIZED", True)
    url = serve_app(fake_mcp.build_app)
    text, is_error = await call_tool_text(url, "list_calendars", {"user_google_email": "user@example.com"})
    assert is_error is False
    assert "Successfully listed 1 calendars" in text


async def test_probe_error_on_closed_port():
    port = _unused_port()
    t0 = time.monotonic()
    with pytest.raises(ProbeError):
        await list_tool_names(f"http://127.0.0.1:{port}/mcp", timeout_s=2.0)
    assert time.monotonic() - t0 < 2.5

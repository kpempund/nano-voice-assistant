"""The next few calendar events, for the Next up panel."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from nano_api.google import AUTH_MARKER
from nano_api.mcp_probe import ProbeError, call_tool_text

DAYS_AHEAD = 7
MAX_ITEMS = 3

# Same line format as agent/nano/mcp/shaping.py (separate package, so it is repeated here).
_EVENT = re.compile(
    r'^\s*-\s*"(?P<title>.*)"\s*\(Starts:\s*(?P<start>\S+?)\s*(?:\[[^\]]*\])?\s*,'
    r"\s*Ends:\s*(?P<end>\S+?)\s*(?:\[[^\]]*\])?\s*\)(?P<extra>.*?)\bID:\s*(?P<id>\S+)"
)


def parse_events(text: str) -> list[dict[str, str]]:
    matches = (_EVENT.match(line) for line in text.splitlines())
    return [
        {k: m.group(k) for k in ("id", "title", "start", "end")}
        for m in matches
        if m and "Status: cancelled" not in m.group("extra")
    ]


async def upcoming_events(
    mcp_url: str, email: str | None, *, now: datetime | None = None, timeout_s: float = 4.0
) -> dict[str, Any]:
    """{"status": "ok" | "signed_out" | "unavailable", "items": [...]}"""
    if email is None:
        return {"status": "signed_out", "items": []}
    start = now or datetime.now(UTC)
    args = {
        "user_google_email": email,
        "time_min": start.isoformat(),
        "time_max": (start + timedelta(days=DAYS_AHEAD)).isoformat(),
        "max_results": 10,  # room for cancelled ones
    }
    try:
        text, is_error = await call_tool_text(mcp_url, "get_events", args, timeout_s=timeout_s)
    except ProbeError:
        return {"status": "unavailable", "items": []}
    if AUTH_MARKER in text:
        return {"status": "signed_out", "items": []}
    if is_error:
        return {"status": "unavailable", "items": []}
    return {"status": "ok", "items": parse_events(text)[:MAX_ITEMS]}

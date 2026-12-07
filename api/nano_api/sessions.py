"""Read-only session log reader and summarizer."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_log = logging.getLogger(__name__)


class UnreadableSession(Exception):
    """Raised when a session JSON file is malformed or missing required keys."""


def _read_and_validate(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise UnreadableSession(f"Cannot parse {path.name}: {e}") from e

    if not isinstance(data, dict):
        raise UnreadableSession(f"{path.name}: root is not an object")

    for required in ("v", "session_id", "started_at", "turns"):
        if required not in data:
            raise UnreadableSession(f"{path.name}: missing {required!r}")

    if not isinstance(data["session_id"], str) or not isinstance(data["turns"], list):
        raise UnreadableSession(f"{path.name}: invalid session_id or turns type")

    try:
        for key in ("started_at", "ended_at"):
            raw_ts = data.get(key)
            if raw_ts is None and key == "ended_at":
                continue
            if datetime.fromisoformat(raw_ts).tzinfo is None:
                raise ValueError(f"{key} is not timezone-aware")
    except (TypeError, ValueError) as e:
        raise UnreadableSession(f"{path.name}: invalid timestamp: {e}") from e

    # Validate tool_calls entries enough to summarize cleanly.
    for turn in data["turns"]:
        if not isinstance(turn, dict):
            raise UnreadableSession(f"{path.name}: turn is not an object")
        tool_calls = turn.get("tool_calls")
        if tool_calls is not None and not isinstance(tool_calls, list):
            raise UnreadableSession(f"{path.name}: tool_calls is not a list")
        for tc in tool_calls or []:
            if not isinstance(tc, dict) or not isinstance(tc.get("tool"), str):
                raise UnreadableSession(f"{path.name}: invalid tool_call entry")

    return data


def _summarize(path: Path, data: dict[str, Any]) -> dict[str, Any]:
    started = datetime.fromisoformat(data["started_at"])
    ended_raw = data.get("ended_at")
    duration_s: int | None = None
    if ended_raw is not None:
        ended = datetime.fromisoformat(ended_raw)
        duration_s = int((ended - started).total_seconds())

    tools = sorted(
        {
            tc["tool"]
            for turn in data["turns"]
            for tc in (turn.get("tool_calls") or [])
        }
    )

    return {
        "session_id": data["session_id"],
        "date": path.parent.name,
        "started_at": data["started_at"],
        "ended_at": ended_raw,
        "duration_s": duration_s,
        "turns": len(data["turns"]),
        "tools": tools,
    }


def list_sessions(root: Path, *, limit: int = 50) -> list[dict[str, Any]]:
    """Return session summaries newest-first, skipping unreadable files."""
    if not root.exists():
        return []
    resolved_root = root.resolve()
    rows: list[tuple[datetime, dict[str, Any]]] = []
    for path in root.glob("*/*.json"):
        try:
            if not path.resolve().is_relative_to(resolved_root):
                continue
            data = _read_and_validate(path)
            summary = _summarize(path, data)
            rows.append((datetime.fromisoformat(summary["started_at"]), summary))
        except (UnreadableSession, TypeError, ValueError, KeyError) as e:
            _log.warning("Skipping unreadable session file %s: %s", path, e)

    rows.sort(key=lambda item: item[0], reverse=True)
    return [summary for _, summary in rows[:limit]]


def read_session(root: Path, session_id: str) -> dict[str, Any]:
    """Read a single session JSON by id, validating id format and root containment."""
    if not SESSION_ID_RE.fullmatch(session_id):
        raise FileNotFoundError(session_id)
    if not root.exists():
        raise FileNotFoundError(session_id)

    resolved_root = root.resolve()
    for path in sorted(root.glob(f"*/{session_id}.json"), reverse=True):
        if not path.resolve().is_relative_to(resolved_root):
            continue
        return _read_and_validate(path)

    raise FileNotFoundError(session_id)

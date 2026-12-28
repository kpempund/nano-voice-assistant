"""Per-session JSON log (design section 11), rewritten atomically after each change."""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from nano.gate import PendingAction

logger = logging.getLogger(__name__)

REPLACE_TRIES = 20
REPLACE_WAIT_S = 0.01


class SessionLog:
    def __init__(self, root: Path, *, config: dict, session_id: str | None = None,
                 user_id: str = "me",
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._now = now
        self.session_id = session_id or uuid.uuid4().hex
        started = now()
        self.path = Path(root) / started.strftime("%Y-%m-%d") / f"{self.session_id}.json"
        self._data: dict = {
            "v": 1,
            "session_id": self.session_id,
            "user_id": user_id,
            "started_at": started.isoformat(),
            "ended_at": None,
            "config": config,
            "turns": [],
        }
        self._write()

    def set_config(self, config: dict) -> None:
        self._data["config"] = config
        self._write()

    def start_turn(self, user_final: str, *, interims: int = 0, cancelled: bool = False) -> int:
        idx = len(self._data["turns"])
        self._data["turns"].append({
            "idx": idx,
            "user": {"final": user_final, "interims": interims, "cancelled": cancelled},
            "tool_calls": [],
            "pending_actions": [],
            "agent": {"text": "", "interrupted": False},
            "latency_ms": {},
        })
        self._write()
        return idx

    def add_tool_call(self, *, server: str, tool: str, args: dict, result_chars: int,
                      ms: int) -> None:
        self._turn()["tool_calls"].append({
            "server": server, "tool": tool, "args": args, "result_chars": result_chars, "ms": ms,
        })
        self._write()

    def upsert_pending(self, action: PendingAction) -> None:
        entry = {"id": action.id, "tool": action.tool, "state": str(action.state),
                 "decided_by": action.decided_by}
        pending = self._turn()["pending_actions"]
        for i, existing in enumerate(pending):
            if existing["id"] == action.id:
                pending[i] = entry
                break
        else:
            pending.append(entry)
        self._write()

    def set_agent(self, text: str, *, interrupted: bool) -> None:
        self._turn()["agent"] = {"text": text, "interrupted": interrupted}
        self._write()

    def set_latency(self, **ms: int | None) -> None:
        self._turn()["latency_ms"] = dict(ms)
        self._write()

    def close(self) -> None:
        self._data["ended_at"] = self._now().isoformat()
        self._write()

    def _turn(self) -> dict:
        if not self._data["turns"]:
            self.start_turn("")
        return self._data["turns"][-1]

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        for _ in range(REPLACE_TRIES):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:  # Windows: the API is reading the file right now
                time.sleep(REPLACE_WAIT_S)
        # Not worth the turn: the next change writes the whole log again.
        logger.warning("session log is in use; this change is written with the next one")

"""SQLite-backed settings store."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "ptt_key": "Ctrl+Space",
    "latency_overlay": False,
    "display_name": "",
}


def validate_setting(key: str, value: Any) -> None:
    """Validate a single setting key/value pair."""
    if key == "ptt_key":
        if not isinstance(value, str) or not (1 <= len(value) <= 32):
            raise ValueError("ptt_key must be a non-empty string up to 32 characters")
    elif key == "latency_overlay":
        if not isinstance(value, bool):
            raise ValueError("latency_overlay must be a boolean")
    elif key == "display_name":
        if not isinstance(value, str) or len(value) > 40:
            raise ValueError("display_name must be a string up to 40 characters")
    else:
        raise ValueError(f"unknown setting key: {key!r}")


class SettingsStore:
    """Key-value settings persisted in SQLite as JSON."""

    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS settings ("
                "key TEXT PRIMARY KEY, "
                "value TEXT NOT NULL)"
            )

    def get_all(self) -> dict[str, Any]:
        result = dict(DEFAULTS)
        with closing(sqlite3.connect(self.db_path)) as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        for key, raw in rows:
            if key in DEFAULTS:
                result[key] = json.loads(raw)
        return result

    def update(self, changes: dict[str, Any]) -> dict[str, Any]:
        for key, value in changes.items():
            validate_setting(key, value)
        if changes:
            with closing(sqlite3.connect(self.db_path)) as conn, conn:
                conn.executemany(
                    "INSERT INTO settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    [
                        (key, json.dumps(value, ensure_ascii=False))
                        for key, value in changes.items()
                    ],
                )
        return self.get_all()

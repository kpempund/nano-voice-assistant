"""SQLite-backed settings store."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from nano_api.voices import PAXA_VOICES, WAYU_VOICES

# Keep both in step with web/src/components/settings/llmOptions.ts
_LEVELS = ("low", "medium", "high", "xhigh", "max")
EFFORTS: dict[str, tuple[str, ...]] = {
    "gpt-6-luna": ("none", *_LEVELS),
    "gpt-6.2-sol": _LEVELS,
    "gpt-6.1-terra": ("none", *_LEVELS),
    "claude-haiku-5-5": _LEVELS,
    "claude-sonnet-5-6": _LEVELS,
    "claude-opus-5-6": _LEVELS,
}

# Keep in step with web/src/components/settings/draft.ts
MAX_BOOST_WORDS = 50
MAX_BOOST_CHARS = 50

DEFAULTS: dict[str, Any] = {
    "ptt_key": "Ctrl+Space",
    "latency_overlay": False,
    "display_name": "",
    "llm_provider": "openai",
    "openai_model": "gpt-6-luna",
    "claude_model": "claude-haiku-5-5",
    "efforts": dict.fromkeys(EFFORTS, "low"),  # reasoning effort, remembered per model
    "tts_provider": "paxa",  # wayu is the local server in services/wayu-tts
    "paxa_voice": "kaprao",  # each engine remembers its own
    "wayu_voice": "f_young_warm",
    "stt_provider": "typhoon",  # both recognizers are served by services/asr
    "stt_boost": [],  # words to listen for; only PoopeyASR uses them
    "particle": "ครับ",  # how Nano ends polite sentences
}

CHOICES: dict[str, tuple[str, ...]] = {
    "llm_provider": ("openai", "claude_code"),
    "tts_provider": ("paxa", "wayu"),
    "stt_provider": ("typhoon", "poopeyasr"),
    "paxa_voice": tuple(PAXA_VOICES),
    "wayu_voice": tuple(WAYU_VOICES),
    "particle": ("ครับ", "ค่ะ"),
    "openai_model": ("gpt-6-luna", "gpt-6.2-sol", "gpt-6.1-terra"),
    "claude_model": ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"),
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
    elif key in CHOICES:
        if value not in CHOICES[key]:
            raise ValueError(f"{key} must be one of {', '.join(CHOICES[key])}")
    elif key == "stt_boost":
        if not (
            isinstance(value, list)
            and len(value) <= MAX_BOOST_WORDS
            and all(isinstance(w, str) and w.strip() and len(w) <= MAX_BOOST_CHARS for w in value)
        ):
            raise ValueError(
                f"stt_boost must be at most {MAX_BOOST_WORDS} words of 1 to {MAX_BOOST_CHARS} characters"
            )
    elif key == "efforts":
        if not isinstance(value, dict):
            raise ValueError("efforts must map model names to effort levels")
        for model, effort in value.items():
            if effort not in EFFORTS.get(model, ()):
                raise ValueError(f"unsupported effort {effort!r} for model {model!r}")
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
            if key not in DEFAULTS:
                continue
            value = json.loads(raw)
            if key in CHOICES and value not in CHOICES[key]:
                continue  # a model that was offered once and later removed
            if key == "efforts":
                known = {m: e for m, e in value.items() if e in EFFORTS.get(m, ())}
                value = {**DEFAULTS["efforts"], **known}
            result[key] = value
        return result

    def update(self, changes: dict[str, Any]) -> dict[str, Any]:
        for key, value in changes.items():
            validate_setting(key, value)
        if "efforts" in changes:  # a change names only the models it touches
            changes = {**changes, "efforts": {**self.get_all()["efforts"], **changes["efforts"]}}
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

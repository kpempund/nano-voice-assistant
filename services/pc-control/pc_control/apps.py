"""The list of apps Nano may touch (apps.yaml), and finding one from what was heard."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import yaml

CLOSE_ENOUGH = 0.85  # speech recognition spells a name a little differently each time


@dataclass(frozen=True)
class Start:
    aumid: str = ""  # Store apps
    exe: str = ""
    args: str = ""


@dataclass(frozen=True)
class App:
    id: str
    name: str
    thai: tuple[str, ...]
    process: str
    start: Start
    can_type: bool

    @property
    def spellings(self) -> set[str]:
        return {_key(s) for s in (self.id, self.name, *self.thai)}


def _key(text: str) -> str:
    return re.sub(r"[\s\-_]+", "", text).casefold()


def _parse(app_id: str, raw: dict) -> App:
    try:
        app = App(
            id=app_id,
            name=str(raw["name"]),
            thai=tuple(raw.get("thai") or ()),
            process=str(raw["process"]),
            start=Start(**(raw["start"] or {})),
            can_type=bool(raw["type"]),
        )
    except KeyError as exc:
        raise ValueError(f"apps.yaml: {app_id} is missing {exc.args[0]!r}") from exc
    if not (app.start.aumid or app.start.exe):
        raise ValueError(f"apps.yaml: {app_id} needs start.aumid or start.exe")
    return app


def load_apps(path: Path) -> dict[str, App]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))["apps"]
    apps = {app_id: _parse(app_id, fields) for app_id, fields in raw.items()}
    owner: dict[str, str] = {}
    for app in apps.values():
        for spelling in app.spellings:
            if spelling in owner:
                raise ValueError(f"apps.yaml: {spelling!r} is used by {owner[spelling]} and {app.id}")
            owner[spelling] = app.id
    return apps


def find_app(apps: dict[str, App], heard: str) -> App | None:
    """The app that was meant, or None when unsure: never guess between two."""
    key = _key(heard)
    if not key:
        return None
    for app in apps.values():
        if key in app.spellings:
            return app
    close = [
        app for app in apps.values()
        if any(SequenceMatcher(None, key, s).ratio() >= CLOSE_ENOUGH for s in app.spellings)
    ]
    return close[0] if len(close) == 1 else None

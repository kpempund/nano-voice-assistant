"""Spellings and hints for some apps (apps.yaml), and finding one of them from what was heard."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import yaml

CLOSE_ENOUGH = 0.85  # speech recognition spells a name a little differently each time


@dataclass(frozen=True)
class Start:
    aumid: str = ""  # Store apps that need arguments
    exe: str = ""
    args: str = ""
    shell: str = ""  # Windows' id for an installed app: what clicking it in the Start menu does


@dataclass(frozen=True)
class App:
    id: str
    name: str
    thai: tuple[str, ...] = ()
    start: Start = Start()
    # how its windows are recognised; see installed.owns
    process: str = ""
    exe: str = ""
    folder: str = ""
    aumid: str = ""
    neighbours: frozenset[str] = frozenset()  # programs that belong to other apps
    # hints; everything must work without them
    quiet: bool = False  # its fields take text while another window is in front
    chat: bool = False

    @property
    def spellings(self) -> set[str]:
        return {key(s) for s in (self.id, self.name, *self.thai)}


def key(text: str) -> str:
    return re.sub(r"[\s\-_]+", "", text).casefold()


def _parse(app_id: str, raw: dict) -> App:
    if "name" not in raw:
        raise ValueError(f"apps.yaml: {app_id} is missing 'name'")
    return App(
        id=app_id, name=str(raw["name"]), thai=tuple(raw.get("thai") or ()),
        start=Start(**(raw.get("start") or {})), process=str(raw.get("process", "")),
        quiet=bool(raw.get("quiet")), chat=bool(raw.get("chat")),
    )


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


def by_spelling(apps: dict[str, App], heard: str) -> App | None:
    return next((app for app in apps.values() if key(heard) in app.spellings), None)


def find_app(apps: dict[str, App], heard: str) -> App | None:
    """The app that was meant, or None when unsure: never guess between two."""
    wanted = key(heard)
    if not wanted:
        return None
    if exact := by_spelling(apps, heard):
        return exact
    close = [
        app for app in apps.values()
        if any(SequenceMatcher(None, wanted, s).ratio() >= CLOSE_ENOUGH for s in app.spellings)
    ]
    return close[0] if len(close) == 1 else None

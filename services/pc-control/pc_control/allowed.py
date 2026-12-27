"""Which apps you allowed Nano to use, and which it may never touch."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Literal

from pc_control.apps import App

Use = Literal["open", "task"]  # "open" covers opening and typing; "task" is working inside the app
USES = ("open", "task")

# You decided these when each part was built.
FROM_THE_START = {
    "open": {"spotify", "discord", "line", "vscode", "cursor", "docker", "chrome", "edge"},
    "task": {"spotify", "discord", "line"},
}

# Text written into a terminal can do anything; the others hold your secrets or the system's settings.
_NEVER_PROGRAMS = {
    "cmd.exe", "powershell.exe", "powershell_ise.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
    "openconsole.exe", "mintty.exe", "bash.exe", "git-bash.exe", "git-cmd.exe", "wsl.exe", "wslg.exe", "ubuntu.exe",
    "alacritty.exe", "wezterm-gui.exe", "tabby.exe", "hyper.exe", "warp.exe", "rio.exe", "kitty.exe", "conemu.exe",
    "conemu64.exe", "cmder.exe", "mobaxterm.exe", "xshell.exe", "securecrt.exe", "nu.exe", "putty.exe", "mysql.exe", "psql.exe",
    "python.exe", "node.exe", "regedit.exe", "mmc.exe", "taskmgr.exe", "keepass.exe", "keepassxc.exe",
    "1password.exe", "bitwarden.exe", "lastpass.exe", "dashlane.exe", "enpass.exe", "nordpass.exe",
}
_NEVER_NAMES = re.compile(
    r"\b(terminal|powershell|command (prompt|line)|git (bash|cmd)|wsl|ubuntu|debian|kali|putty|conemu\w*|cmder|mobaxterm|xshell|registry editor|"
    r"task manager|keepass\w*|1password|bitwarden|lastpass|dashlane|enpass|nordpass|proton pass|roboform|"
    r"password manager|\w*authenticator)\b|^(run|warp)$", re.I)

log = logging.getLogger("pc_control")


def never(app: App, program: str = "") -> bool:
    """`program` is the one that really owns the window: a shortcut can have any name."""
    if any(p.lower().rpartition("\\")[2] in _NEVER_PROGRAMS for p in (app.exe, app.process, program)):
        return True
    return bool(_NEVER_NAMES.search(app.name)) or "windowsterminal" in f"{app.aumid}{program}".lower()


class Allowed:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._apps: dict[str, list[str]] = {}
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        try:
            apps = json.loads(text)["apps"]
            self._apps = {str(app): [use for use in USES if use in uses] for app, uses in apps.items()}
        except (ValueError, TypeError, KeyError, AttributeError):
            log.warning("%s is damaged; asking again for every app", path.name)
            os.replace(path, path.with_name(path.name + ".bad"))

    def may(self, app: App, use: Use) -> bool:
        return not never(app) and (app.id in FROM_THE_START[use] or use in self._apps.get(app.id, ()))

    def allow(self, app: App, use: Use) -> None:
        if never(app):
            raise PermissionError(app.name)
        uses = {*self._apps.get(app.id, ()), "open", use}
        self._apps[app.id] = [u for u in USES if u in uses]
        self._save()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        draft = self._path.with_name(self._path.name + ".tmp")
        draft.write_text(json.dumps({"v": 1, "apps": self._apps}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(draft, self._path)

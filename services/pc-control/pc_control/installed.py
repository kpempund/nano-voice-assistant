"""Every app installed on this PC, from Windows' own list, and finding one from what was heard."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

import comtypes.client

from pc_control.apps import App, Start, by_spelling, find_app, key

READ_AGAIN_S = 30.0  # at most this often, when a name is not found
OFFER_FROM = 0.5


@dataclass(frozen=True)
class Installed:
    name: str
    aumid: str  # Windows' id for it; also starts it
    exe: str = ""
    folder: str = ""  # a Store app's


def keep(name: str, target: str, folder: str) -> bool:
    """Programs only: no web links, documents or uninstallers."""
    return bool(folder or target.lower().endswith(".exe")) and not re.search(r"\buninstall", name, re.I)


def program_of(aumid: str, target: str) -> str:
    """Windows lists its own File Explorer as a folder, not as a program."""
    return os.path.expandvars(r"%SystemRoot%\explorer.exe") if aumid == "Microsoft.Windows.Explorer" else target


def read_installed() -> list[Installed]:
    shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
    items = shell.NameSpace("shell:AppsFolder").Items()
    found = []
    for i in range(items.Count):
        item = items.Item(i)
        name = item.Name
        target = program_of(item.Path, item.ExtendedProperty("System.Link.TargetParsingPath") or "")
        folder = item.ExtendedProperty("System.AppUserModel.PackageInstallPath") or ""
        if keep(name, target, folder):
            found.append(Installed(name, item.Path, target, folder))
    return found


class InstalledApps:
    def __init__(self, *, read: Callable[[], list[Installed]] = read_installed,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._read = read
        self._clock = clock
        self._apps: list[Installed] | None = None
        self._read_at = 0.0

    def all(self) -> list[Installed]:
        if self._apps is None:
            self._apps, self._read_at = self._read(), self._clock()
        return self._apps

    def look_again(self) -> bool:
        """An app may have been installed since. False when the list is still fresh."""
        if self._apps is not None and self._clock() - self._read_at < READ_AGAIN_S:
            return False
        self._apps = None
        self.all()
        return True


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.casefold()))


class Catalog:
    """The apps in apps.yaml with their spellings and hints, then everything else that is installed."""

    def __init__(self, known: dict[str, App], installed: InstalledApps) -> None:
        self._known = known
        self._installed = installed

    def find(self, heard: str) -> App | None:
        """None when unsure: never guess between two."""
        if not key(heard):
            return None
        found = self._find(heard)
        if found is None and self._installed.look_again():
            found = self._find(heard)
        return found

    def by_id(self, app_id: str) -> App | None:
        if app_id in self._known:
            return self._with_start(self._known[app_id])
        return next((self._app(a) for a in self._installed.all() if a.aumid == app_id), None)

    def _find(self, heard: str) -> App | None:
        if known := by_spelling(self._known, heard):
            return self._with_start(known)
        apps, wanted, words = self._installed.all(), key(heard), _words(heard)
        for fits in (
            lambda a: key(a.name) == wanted,
            lambda a: bool(words) and words <= _words(a.name),
        ):
            if same := [a for a in apps if fits(a)]:
                if len({a.aumid for a in same}) > 1:
                    return None
                known = by_spelling(self._known, same[0].name)
                return self._with_start(known) if known else self._app(same[0])
        # a loose spelling comes last: "Microsoft Edge Dev" is close to Edge, but it is another app
        known = find_app(self._known, heard)
        return self._with_start(known) if known else None

    def close(self, heard: str, limit: int = 5) -> list[str]:
        """Names to offer when find() is unsure."""
        wanted, words = key(heard), _words(heard)
        if not wanted:
            return []
        names = {a.name for a in self._installed.all()} | {a.name for a in self._known.values()}

        def score(name: str) -> float:
            shared = len(words & _words(name)) / len(words) if words else 0
            return max(shared, SequenceMatcher(None, wanted, key(name)).ratio())

        ranked = sorted(((score(n), n) for n in names), key=lambda x: (-x[0], x[1]))
        return [name for value, name in ranked if value >= OFFER_FROM][:limit]

    def _with_start(self, app: App) -> App:
        """A known app, started and recognised the way this PC has it."""
        here = next((a for a in self._installed.all() if key(a.name) in app.spellings), None)
        if here is None:
            return app
        start = Start(shell=here.aumid)
        if app.start.args and not app.start.exe:
            start = Start(aumid=here.aumid, args=app.start.args) if here.folder else Start(
                exe=here.exe, args=app.start.args)
        return replace(app, start=start, exe=here.exe, folder=here.folder, aumid=here.aumid,
                       neighbours=self._neighbours(here))

    def _app(self, here: Installed) -> App:
        return App(id=here.aumid, name=here.name, start=Start(shell=here.aumid), exe=here.exe,
                   folder=here.folder, aumid=here.aumid, neighbours=self._neighbours(here))

    def _neighbours(self, here: Installed) -> frozenset[str]:
        return frozenset(a.exe.lower() for a in self._installed.all() if a.exe and a.exe.lower() != here.exe.lower())


def _under(path: str, folder: str) -> bool:
    return bool(folder) and path.startswith(folder.lower().rstrip("\\") + "\\")


def _own_folder(exe: str) -> str:
    """The folder of a program, unless many programs share it."""
    folder = exe.lower().rpartition("\\")[0]
    shared = ("c:\\windows", "\\downloads", "\\desktop", "\\program files", "\\program files (x86)")
    return "" if folder.startswith(shared[0]) or folder.endswith(shared[1:]) or folder.count("\\") < 2 else folder


def owns(app: App, program: str, window_id: str) -> int:
    """2: this window is certainly the app's. 1: a program from the app's own folder. 0: not its window."""
    program = program.lower()
    if app.aumid and window_id == app.aumid or app.exe and program == app.exe.lower():
        return 2
    if app.process and program.rpartition("\\")[2] == app.process.lower() or _under(program, app.folder):
        return 2
    return int(_under(program, _own_folder(app.exe)) and program not in app.neighbours)

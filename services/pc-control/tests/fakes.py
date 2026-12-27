"""In-memory stand-ins for the Windows parts, so the rules can be tested without touching the PC."""

from pathlib import Path

from pc_control.actions import Actions
from pc_control.allowed import Allowed
from pc_control.apps import load_apps
from pc_control.desktop import Focus, Window
from pc_control.installed import Catalog, InstalledApps
from pc_control.media import MediaSession

APPS = load_apps(Path(__file__).resolve().parents[1] / "apps.yaml")


class FakeMedia:
    def __init__(self, *, current=None, refuses=False, **playing):
        self.playing = dict(playing)
        self._current = current
        self.refuses = refuses
        self.sent = []

    def sessions(self):
        return [MediaSession(app, on) for app, on in self.playing.items()]

    def current(self):
        return self._current

    def send(self, app, command):
        self.sent.append((app, command))
        if self.refuses:
            return False
        if command in ("play", "pause"):
            self.playing[app] = command == "play"
        return True


class FakeVolume:
    def __init__(self, level, muted=False):
        self.level, self.muted = level, muted

    def get(self):
        return self.level, self.muted

    def set_level(self, level):
        self.level = level

    def set_muted(self, muted):
        self.muted = muted


class InMemory(Allowed):
    """Permissions that are not written anywhere."""

    def __init__(self, **apps):
        self._apps = apps

    def _save(self):
        pass


def actions(installed_apps=(), **parts):
    clock = getattr(parts.get("desktop"), "clock", None) or FakeClock()
    return Actions(apps=Catalog(APPS, installed(installed_apps)), allowed=InMemory(), clock=clock, sleep=clock.sleep, **parts)


class FakeClock:
    """Time that moves only when someone sleeps."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeDesktop:
    def __init__(self, *, windows=None, front="chrome.exe", missing=False, process="", appears_after=None,
                 refuses_front=False, admin=()):
        self.open = {name: list(ids) for name, ids in (windows or {}).items()}
        self.front = front
        self.front_hwnd = 0
        self.missing, self.process, self.appears_after = missing, process, appears_after
        self.refuses_front, self.admin = refuses_front, set(admin)
        self.clock = FakeClock()
        self.started, self.fronted, self.flashed, self.calls = [], [], [], []
        self._started_at = None
        self._focus = None

    def windows_of(self, app):
        return self.windows(app.process or app.exe.rpartition("\\")[2])

    def windows(self, process):
        self.calls.append("windows")
        if self._started_at is not None and process == self.process \
                and self.clock.now - self._started_at >= self.appears_after:
            self.open.setdefault(process, [1])
        return [Window(h, (0, 0, 800, 600), False) for h in self.open.get(process, [])]

    def start(self, start):
        self.calls.append("start")
        if self.missing:
            raise FileNotFoundError(start.exe or start.aumid)
        self.started.append(start)
        self._started_at = self.clock.now

    def bring_forward(self, hwnd):
        if self.refuses_front:
            return False
        self.fronted.append(hwnd)
        self.front_hwnd = hwnd
        self.front = next(name for name, ids in self.open.items() if hwnd in ids)
        return True

    def front_process(self):
        return self.front

    def program(self, hwnd):
        return ""

    def front_window(self):
        return self.front_hwnd

    def is_admin(self, hwnd):
        return hwnd in self.admin

    def flash(self, hwnd):
        self.flashed.append(hwnd)

    def focus(self):
        return self._focus


class FakeKeyboard:
    def __init__(self, *, modifiers_released_after=0.0, blocked=False, on_send=None):
        self.sent = []
        self.released_after = modifiers_released_after
        self.blocked, self.on_send = blocked, on_send
        self.clock = None  # set by ready()

    def send(self, text):
        if self.blocked:
            return False
        self.sent.append(text)
        if self.on_send:
            self.on_send()
        return True

    def keys_held(self):
        return self.clock is not None and self.clock.now < self.released_after


def ready(process, *, focus="field", rect=(0, 0, 0, 0), front_changes_after_chunks=None, keyboard=None):
    """The app is open and its text field has the focus."""
    desktop = FakeDesktop(windows={process: [1]})
    desktop._focus = Focus(process, editable=True, password=False, rect=rect) if focus == "field" else focus
    if keyboard is not None:
        keyboard.clock = desktop.clock
        if front_changes_after_chunks is not None:
            def switch():
                if len(keyboard.sent) == front_changes_after_chunks:
                    desktop.front = "chrome.exe"
            keyboard.on_send = switch
    return desktop


class FakeCursor:
    def __init__(self, *, broken=False):
        self.shown, self.broken = [], broken

    def _show(self, *what):
        if self.broken:
            raise OSError("no window")
        self.shown.append(what)

    def point(self, x, y, label):
        self._show("point", x, y, label)

    def toast(self, label):
        self._show("toast", label)

    def done(self):
        self._show("done")

    def close(self):
        pass


def installed(apps=()):
    """Windows' app list, without Windows."""
    clock = FakeClock()
    source = InstalledApps(read=lambda: list(apps), clock=clock)
    source.clock = clock
    return source

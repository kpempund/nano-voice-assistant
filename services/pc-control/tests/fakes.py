"""In-memory stand-ins for the Windows parts, so the rules can be tested without touching the PC."""

from pathlib import Path

from pc_control.actions import Actions
from pc_control.apps import load_apps
from pc_control.desktop import Window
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


def actions(**parts):
    clock = getattr(parts.get("desktop"), "clock", None) or FakeClock()
    return Actions(apps=APPS, clock=clock, sleep=clock.sleep, **parts)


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
        self.missing, self.process, self.appears_after = missing, process, appears_after
        self.refuses_front, self.admin = refuses_front, set(admin)
        self.clock = FakeClock()
        self.started, self.fronted, self.flashed, self.calls = [], [], [], []
        self._started_at = None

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
        self.front = next(name for name, ids in self.open.items() if hwnd in ids)
        return True

    def front_process(self):
        return self.front

    def is_admin(self, hwnd):
        return hwnd in self.admin

    def flash(self, hwnd):
        self.flashed.append(hwnd)

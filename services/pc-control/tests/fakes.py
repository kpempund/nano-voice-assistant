"""In-memory stand-ins for the Windows parts, so the rules can be tested without touching the PC."""

from pathlib import Path

from pc_control.actions import Actions
from pc_control.apps import load_apps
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
    return Actions(apps=APPS, **parts)

"""The rules of every action. No Windows calls here: those live in the parts passed in."""

from __future__ import annotations

import re
import time
import unicodedata
from collections.abc import Callable

from pc_control.apps import App, find_app
from pc_control.result import Result, refused
from pc_control.stop import StopFlag

VOLUME_STEP = 10
OPEN_WAIT_S = 10.0
POLL_S = 0.1
MAX_TEXT = 1000
CHUNK = 20
KEYS_WAIT_S = 1.0
FOCUS_WAIT_S = 1.5  # an app built on a web engine needs a moment before it reports its fields
MEDIA_COMMANDS = ("play", "pause", "next", "previous")


def clean_text(text: str) -> str:
    """No line breaks or tabs: Enter would send a chat message or run a line in a terminal."""
    text = re.sub(r"\r\n|[\n\r\t\v\f\x85\u2028\u2029]", " ", text)
    return "".join(c for c in text if unicodedata.category(c) != "Cc").strip()


class Actions:
    def __init__(
        self,
        *,
        apps: dict[str, App],
        desktop=None,
        media=None,
        volume=None,
        keyboard=None,
        stop: StopFlag | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._apps = apps
        self._desktop = desktop
        self._clock = clock
        self._sleep = sleep
        self._media = media
        self._volume = volume
        self._keyboard = keyboard
        self._stop = stop or StopFlag()
        self._paused_by_nano: list[str] = []

    def media(self, command: str) -> Result:
        if command not in MEDIA_COMMANDS:
            return refused("bad_command")
        sessions = self._media.sessions()
        playing = list(dict.fromkeys(s.app for s in sessions if s.playing))
        if command == "pause":
            targets = playing
        elif command == "play":
            open_now = {s.app for s in sessions}
            targets = [app for app in self._paused_by_nano if app in open_now and app not in playing]
            if not targets and playing:
                return Result(True)
        else:
            targets = playing[:1]
        if not targets and command != "pause":
            current = self._media.current()
            targets = [current] if current else []
        if not targets:
            return refused("nothing_playing")
        if command == "pause":
            self._paused_by_nano = targets
        elif command == "play":
            self._paused_by_nano = []
        done = [self._media.send(app, command) for app in targets]
        return Result(True) if all(done) else refused("failed")

    def volume(self, command: str, level: int | None = None) -> Result:
        now, muted = self._volume.get()
        if command == "set":
            if level is None or not 0 <= level <= 100:
                return refused("bad_level")
            target = level
        elif command in ("up", "down"):
            target = min(100, max(0, now + (VOLUME_STEP if command == "up" else -VOLUME_STEP)))
        elif command in ("mute", "unmute"):
            target = now
        else:
            return refused("bad_command")
        if target != now:
            self._volume.set_level(target)
        wants_mute = {"mute": True, "down": muted}.get(command, False)
        if wants_mute != muted:
            self._volume.set_muted(wants_mute)
        return Result(True, data={"level": target, "muted": wants_mute})

    def open_app(self, app: str) -> Result:
        known = find_app(self._apps, app)
        if known is None:
            return refused("unknown_app")
        windows = self._desktop.windows(known.process)
        started = not windows
        if started:
            try:
                self._desktop.start(known.start)
            except FileNotFoundError:
                return refused("not_installed", app=known.name)
            windows = self._wait_for_window(known)
            if not windows:
                return refused("open_timeout", app=known.name)
        return self._to_front(known, windows[0].hwnd) or Result(True, data={"app": known.name, "started": started})

    def _wait_for_window(self, app: App) -> list:
        self._wait(lambda: bool(self._desktop.windows(app.process)), OPEN_WAIT_S)
        return self._desktop.windows(app.process)

    def _to_front(self, app: App, hwnd: int) -> Result | None:
        """None when it worked."""
        if self._desktop.is_admin(hwnd):
            return refused("admin_window", app=app.name)
        if not self._desktop.bring_forward(hwnd):
            self._desktop.flash(hwnd)
            return refused("front_refused", app=app.name)
        return None

    def cancel(self) -> None:
        """Called from another thread while an action runs."""
        self._stop.set()

    def type_text(self, app: str, text: str) -> Result:
        known = find_app(self._apps, app)
        if known is None:
            return refused("unknown_app")
        if not known.can_type:
            return refused("cannot_type", app=known.name)
        text = clean_text(text)
        if not text:
            return refused("empty")
        if len(text) > MAX_TEXT:
            return refused("too_long")
        windows = self._desktop.windows(known.process)
        if not windows:
            return refused("not_running", app=known.name)
        self._stop.clear()
        if problem := self._to_front(known, windows[0].hwnd):
            return problem
        if not self._wait(lambda: not self._keyboard.keys_held(), KEYS_WAIT_S):
            return refused("keys_held", app=known.name)
        self._wait(lambda: self._field_problem(known) != "no_text_field", FOCUS_WAIT_S)

        for typed in range(0, len(text), CHUNK):
            problem = "stopped" if self._stop.is_set() else self._field_problem(known)
            if not problem and not self._keyboard.send(text[typed:typed + CHUNK]):
                problem = "failed"
            if problem:
                return refused(problem, app=known.name, typed=typed)
        return Result(True, data={"app": known.name, "typed": len(text)})

    def _field_problem(self, app: App) -> str | None:
        """Checked before every chunk: you may click somewhere else while Nano types."""
        if self._desktop.front_process().lower() != app.process.lower():
            return "window_changed"
        focus = self._desktop.focus()
        if focus is not None and focus.password:
            return "password_field"
        if focus is None or not focus.editable or focus.process.lower() != app.process.lower():
            return "no_text_field"
        return None

    def _wait(self, done: Callable[[], bool], seconds: float) -> bool:
        deadline = self._clock() + seconds
        while not done():
            if self._clock() >= deadline:
                return False
            self._sleep(POLL_S)
        return True

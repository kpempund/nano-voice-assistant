"""The rules of every action. No Windows calls here: those live in the parts passed in."""

from __future__ import annotations

import time
from collections.abc import Callable

from pc_control.apps import App, find_app
from pc_control.result import Result, refused

VOLUME_STEP = 10
OPEN_WAIT_S = 10.0
POLL_S = 0.1
MEDIA_COMMANDS = ("play", "pause", "next", "previous")


class Actions:
    def __init__(
        self,
        *,
        apps: dict[str, App],
        desktop=None,
        media=None,
        volume=None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._apps = apps
        self._desktop = desktop
        self._clock = clock
        self._sleep = sleep
        self._media = media
        self._volume = volume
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
        deadline = self._clock() + OPEN_WAIT_S
        while self._clock() < deadline:
            self._sleep(POLL_S)
            if windows := self._desktop.windows(app.process):
                return windows
        return []

    def _to_front(self, app: App, hwnd: int) -> Result | None:
        """None when it worked."""
        if self._desktop.is_admin(hwnd):
            return refused("admin_window", app=app.name)
        if not self._desktop.bring_forward(hwnd):
            self._desktop.flash(hwnd)
            return refused("front_refused", app=app.name)
        return None

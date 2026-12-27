"""The rules of every action. No Windows calls here: those live in the parts passed in."""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from collections.abc import Callable

from pc_control.allowed import USES, Allowed, never
from pc_control.apps import App
from pc_control.cursor import Cursor, NullCursor
from pc_control.installed import Catalog
from pc_control.result import Result, refused
from pc_control.stop import StopFlag

VOLUME_STEP = 10
OPEN_WAIT_S = 10.0
POLL_S = 0.1
MAX_TEXT = 1000
STORE_APP_FRAME = "ApplicationFrameHost.exe"  # draws the windows of Store apps
CHUNK = 20
KEYS_WAIT_S = 1.0
FOCUS_WAIT_S = 1.5  # an app built on a web engine needs a moment before it reports its fields
MEDIA_COMMANDS = {"play": "เล่นเพลง", "pause": "หยุดเพลง", "next": "เพลงถัดไป", "previous": "เพลงก่อนหน้า"}

log = logging.getLogger("pc_control")


def clean_text(text: str) -> str:
    """No line breaks or tabs: Enter would send a chat message or run a line in a terminal."""
    text = re.sub(r"\r\n|[\n\r\t\v\f\x85\u2028\u2029]", " ", text)
    return "".join(c for c in text if unicodedata.category(c) != "Cc").strip()


class Actions:
    def __init__(
        self,
        *,
        apps: Catalog,
        allowed: Allowed,
        desktop=None,
        media=None,
        volume=None,
        keyboard=None,
        cursor: Cursor | None = None,
        stop: StopFlag | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._apps = apps
        self._allowed = allowed
        self._desktop = desktop
        self._clock = clock
        self._sleep = sleep
        self._media = media
        self._volume = volume
        self._keyboard = keyboard
        self._cursor = cursor or NullCursor()
        self._stop = stop or StopFlag()
        self._paused_by_nano: list[str] = []

    def _show(self, call: str, *args) -> None:
        """The cursor is a courtesy: when it fails, the action still counts."""
        try:
            getattr(self._cursor, call)(*args)
        except Exception:
            log.exception("cursor failed")

    def media(self, command: str) -> Result:
        result = self._media_command(command)
        if result.ok:
            self._show("toast", MEDIA_COMMANDS[command])
        return result

    def _media_command(self, command: str) -> Result:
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
        self._show("toast", "ปิดเสียง" if wants_mute else f"{'เปิดเสียง' if command == 'unmute' else 'เสียง'} {target}%")
        return Result(True, data={"level": target, "muted": wants_mute})

    def find_app(self, app: str, use: str) -> Result:
        """Which app that is, and whether you allowed it. Touches nothing."""
        if use not in USES:
            return refused("bad_command")
        known, problem = self.look_up(app, use)
        return problem or Result(True, data={"app": known.name, "id": known.id})

    def look_up(self, app: str, use: str) -> tuple[App | None, Result | None]:
        known = self._apps.find(app)
        if known is None:
            return None, refused("unknown_app", close=self._apps.close(app))
        if never(known):
            return known, refused("never_app", app=known.name)
        if not self._allowed.may(known, use):
            return known, refused("needs_ok", app=known.name, id=known.id)
        return known, None

    def allow_app(self, app_id: str, use: str) -> Result:
        """Only after you said yes: the agent's gate calls this, the model cannot."""
        known = self._apps.by_id(app_id)
        if known is None:
            return refused("unknown_app")
        if use not in USES:
            return refused("bad_command")
        if never(known):
            return refused("never_app", app=known.name)
        self._allowed.allow(known, use)
        return Result(True, data={"app": known.name})

    def open_app(self, app: str) -> Result:
        known, problem = self.look_up(app, "open")
        if problem:
            return problem
        self._stop.clear()
        windows = self._desktop.windows_of(known)
        started = not windows
        if started:
            try:
                self._desktop.start(known.start)
            except FileNotFoundError:
                return refused("not_installed", app=known.name)
            windows = self._wait_for_window(known)
            if self._stop.is_set():
                return refused("stopped", app=known.name)
            if not windows:
                return refused("open_timeout", app=known.name)
        if problem := self._to_front(known, windows[0].hwnd):
            return problem
        self._point(known, f"เปิด {known.name}")
        self._show("done")
        return Result(True, data={"app": known.name, "started": started})

    def _point(self, app: App, label: str, field: tuple[int, int, int, int] = (0, 0, 0, 0)) -> None:
        """At the field if it has a size, else in the middle of the window (read again: it may have been minimised)."""
        left, top, right, bottom = field
        if right > left and bottom > top:
            x = left + min(60, (right - left) // 2)
        elif windows := self._desktop.windows_of(app):
            left, top, right, bottom = windows[0].rect
            x = (left + right) // 2
        else:
            return
        self._show("point", x, (top + bottom) // 2, label)

    def _wait_for_window(self, app: App) -> list:
        self._wait(lambda: bool(self._desktop.windows_of(app)), OPEN_WAIT_S)
        return self._desktop.windows_of(app)

    def _to_front(self, app: App, hwnd: int) -> Result | None:
        """None when it worked."""
        if never(app, self._desktop.program(hwnd)):
            return refused("never_app", app=app.name)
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
        known, problem = self.look_up(app, "open")
        if problem:
            return problem
        text = clean_text(text)
        if not text:
            return refused("empty")
        if len(text) > MAX_TEXT:
            return refused("too_long")
        windows = self._desktop.windows_of(known)
        if not windows:
            return refused("not_running", app=known.name)
        self._stop.clear()
        if problem := self._to_front(known, windows[0].hwnd):
            return problem
        window = self._desktop.front_window(), self._desktop.front_process()
        if not self._keys_free():
            return refused("stopped" if self._stop.is_set() else "keys_held", app=known.name, typed=0)
        self._wait(lambda: self._field_problem(window) != "no_text_field", FOCUS_WAIT_S)

        if problem := self._field_problem(window):
            return refused(problem, app=known.name, typed=0)
        focus = self._desktop.focus()
        self._point(known, "กำลังพิมพ์", focus.rect if focus else (0, 0, 0, 0))
        try:
            return self._type(known, window, text)
        finally:
            self._show("done")

    def _type(self, known: App, window: tuple[int, str], text: str) -> Result:
        for typed in range(0, len(text), CHUNK):
            held = not self._keys_free()  # first: it may wait, and the field must be checked last
            problem = "stopped" if self._stop.is_set() else "keys_held" if held else self._field_problem(window)
            if not problem and not self._keyboard.send(text[typed:typed + CHUNK]):
                problem = "failed"
            if problem:
                return refused(problem, app=known.name, typed=typed)
        return Result(True, data={"app": known.name, "typed": len(text)})

    def _keys_free(self) -> bool:
        """Ctrl or the like held down would turn the letters into shortcuts."""
        return self._wait(lambda: not self._keyboard.keys_held(), KEYS_WAIT_S)

    def _field_problem(self, window: tuple[int, str]) -> str | None:
        """Checked before every chunk: you may click somewhere else, even another window of the same app."""
        if (self._desktop.front_window(), self._desktop.front_process()) != window:
            return "window_changed"
        focus = self._desktop.focus()
        if focus is not None and focus.password:
            return "password_field"
        if focus is None or not focus.editable or window[1] not in (focus.process, STORE_APP_FRAME):
            return "no_text_field"
        return None

    def _wait(self, done: Callable[[], bool], seconds: float) -> bool:
        """False when time ran out or the user stopped it."""
        deadline = self._clock() + seconds
        while not done():
            if self._stop.is_set() or self._clock() >= deadline:
                return False
            self._sleep(POLL_S)
        return True

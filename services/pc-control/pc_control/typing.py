"""Types into the window in front, and checks before every few letters that it is still the right place."""

from __future__ import annotations

import re
import time
import unicodedata
from collections.abc import Callable

from pc_control.apps import App
from pc_control.result import Result, refused
from pc_control.stop import StopFlag

MAX_TEXT = 1000
CHUNK = 20
KEYS_WAIT_S = 1.0
POLL_S = 0.1
STORE_APP_FRAME = "ApplicationFrameHost.exe"  # draws the windows of Store apps


def clean_text(text: str) -> str:
    """No line breaks or tabs: Enter would send a chat message or run a line in a terminal."""
    text = re.sub(r"\r\n|[\n\r\t\v\f\x85\u2028\u2029]", " ", text)
    return "".join(c for c in text if unicodedata.category(c) != "Cc").strip()


class Typer:
    def __init__(self, desktop, keyboard, *, stop: StopFlag, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._desktop = desktop
        self._keyboard = keyboard
        self._stop = stop
        self._clock = clock
        self._sleep = sleep

    def type(self, app: App, window: tuple[int, str], text: str, *, blind: bool = False) -> Result:
        """`window` is the one in front and its program. `blind`: the app does not tell Windows about its fields."""
        for typed in range(0, len(text), CHUNK):
            held = not self.keys_free()  # first: it may wait, and the field must be checked last
            problem = "stopped" if self._stop.is_set() else "keys_held" if held else \
                self.field_problem(window, blind=blind)
            if not problem and not self._keyboard.send(text[typed:typed + CHUNK]):
                problem = "failed"
            if problem:
                return refused(problem, app=app.name, typed=typed)
        return Result(True, data={"app": app.name, "typed": len(text)})

    def keys_free(self) -> bool:
        """Ctrl or the like held down would turn the letters into shortcuts."""
        deadline = self._clock() + KEYS_WAIT_S
        while self._keyboard.keys_held():
            if self._stop.is_set() or self._clock() >= deadline:
                return False
            self._sleep(POLL_S)
        return True

    def field_problem(self, window: tuple[int, str], *, blind: bool = False) -> str | None:
        """Checked before every chunk: you may click somewhere else, even another window of the same app."""
        if (self._desktop.front_window(), self._desktop.front_process()) != window:
            return "window_changed"
        focus = self._desktop.focus()
        if focus is not None and focus.password:
            return "password_field"
        if not blind and (focus is None or not focus.editable or window[1] not in (focus.process, STORE_APP_FRAME)):
            return "no_text_field"
        return None

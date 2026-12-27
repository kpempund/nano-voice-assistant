"""Stopping an action: Esc twice within a second, in any app."""

from __future__ import annotations

import ctypes
import threading
import time
from collections.abc import Callable

VK_ESCAPE = 0x1B
TWICE_WITHIN_S = 1.0
POLL_S = 0.02

StopFlag = threading.Event


def esc_down() -> bool:
    return bool(ctypes.windll.user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)


class EscWatcher:
    """Asks Windows about the Esc key only. No keyboard hook: this program never sees what you type."""

    def __init__(self, *stops: StopFlag, key_down: Callable[[], bool] = esc_down,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._stops = stops
        self._key_down = key_down
        self._clock = clock
        self._was_down = False
        self._last_press = float("-inf")

    def poll(self) -> None:
        down = self._key_down()
        if down and not self._was_down:
            now = self._clock()
            if now - self._last_press <= TWICE_WITHIN_S:
                for stop in self._stops:
                    stop.set()
            self._last_press = now
        self._was_down = down

    def start(self) -> None:
        def run() -> None:
            while True:
                self.poll()
                time.sleep(POLL_S)

        threading.Thread(target=run, name="esc", daemon=True).start()

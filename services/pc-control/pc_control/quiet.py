"""Acts in a window behind yours, and gives the front back when an app takes it."""

from __future__ import annotations

import ctypes
import time
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes

from pc_control.desktop import GWL_EXSTYLE, _pid, at_the_front, frame, kernel32, user32, windows_above

WS_EX_NOACTIVATE = 0x08000000
LSFW_LOCK, LSFW_UNLOCK = 1, 2
MOUSE_BUTTONS = (0x01, 0x02, 0x04)
EDGE = 8  # px

user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
kernel32.GetTickCount.restype = wintypes.DWORD


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]


class Quiet:
    def __init__(self, desktop) -> None:
        self._desktop = desktop

    @contextmanager
    def hold(self, hwnd: int, settle_s: float = 0.3) -> Iterator[None]:
        """Your window stays in front while something is done to this one, or comes back right after."""
        before, began = self._desktop.front_window(), time.monotonic()
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ours = not style & WS_EX_NOACTIVATE
        if ours:
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE)
        _lock(LSFW_LOCK)
        try:
            yield
            time.sleep(settle_s)
        finally:
            _lock(LSFW_UNLOCK)
            if ours:
                style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style & ~WS_EX_NOACTIVATE)
            if self.idle_s() >= time.monotonic() - began:  # else you clicked or typed: the front is your choice
                self._give_back(before, hwnd)

    @contextmanager
    def borrow(self, hwnd: int) -> Iterator[bool]:
        """This window in front for a moment. Yields whether it came forward."""
        before = self._desktop.front_window()
        self._clicked()  # forget clicks from before
        try:
            yield self._desktop.bring_forward(hwnd)
        finally:
            if not self._clicked():  # Nano's own typing counts as input to Windows, so only your clicks tell
                self._give_back(before, hwnd)

    def _give_back(self, before: int, hwnd: int) -> None:
        now = self._desktop.front_window()
        if before and before != now and _pid(now) == _pid(hwnd) != _pid(before):
            self._desktop.bring_forward(before)

    def covered(self, hwnd: int) -> bool:
        """You cannot see any of it."""
        if user32.IsIconic(hwnd):
            return True
        l, t, r, b = frame(hwnd)
        for other in windows_above(hwnd):
            ol, ot, or_, ob = frame(other)
            if ol <= l + EDGE and ot <= t + EDGE and or_ >= r - EDGE and ob >= b - EDGE:
                return True
        return False

    def idle_s(self) -> float:
        """Seconds since the last key or mouse input."""
        last = _LastInput(ctypes.sizeof(_LastInput))
        user32.GetLastInputInfo(ctypes.byref(last))
        return ((kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000

    def _clicked(self) -> bool:
        """A mouse button went down since the last call."""
        return any([user32.GetAsyncKeyState(b) & 0x8001 for b in MOUSE_BUTTONS])  # a list: ask about every button


def _lock(state: int) -> None:
    with at_the_front():  # Windows takes this only from the thread in front
        user32.LockSetForegroundWindow(state)

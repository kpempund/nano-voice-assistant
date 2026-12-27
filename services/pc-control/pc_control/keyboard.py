"""Types text as Unicode key events, so the keyboard layout does not matter."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x2
VK_RETURN = 0x0D
KEYEVENTF_UNICODE = 0x4
# Shift, Ctrl, Alt, both Win keys, and Space: Ctrl+Space is the talk key
HELD_KEYS = (0x10, 0x11, 0x12, 0x5B, 0x5C, 0x20)


class _KeyInput(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Union(ctypes.Union):
    _fields_ = [("key", _KeyInput), ("size_of_mouse_input", ctypes.c_byte * 32)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


class Keyboard:
    def send(self, text: str) -> bool:
        """False when Windows blocked it."""
        raw = text.encode("utf-16-le")
        events = (_Input * len(raw))()  # two bytes a unit, two events a unit
        for i in range(0, len(raw), 2):
            unit = int.from_bytes(raw[i:i + 2], "little")
            for j, flags in enumerate((KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)):
                events[i + j].type = INPUT_KEYBOARD
                events[i + j].u.key = _KeyInput(0, unit, flags, 0, 0)
        return user32.SendInput(len(events), events, ctypes.sizeof(_Input)) == len(events)

    def enter(self) -> bool:
        events = (_Input * 2)()
        for event, flags in zip(events, (0, KEYEVENTF_KEYUP)):
            event.type = INPUT_KEYBOARD
            event.u.key = _KeyInput(VK_RETURN, 0, flags, 0, 0)
        return user32.SendInput(2, events, ctypes.sizeof(_Input)) == 2

    def keys_held(self) -> bool:
        return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in HELD_KEYS)

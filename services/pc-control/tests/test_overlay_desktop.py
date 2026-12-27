"""The real cursor window, on every monitor. Moves nothing of yours."""

import ctypes
import time
from ctypes import wintypes

import pytest
from PIL import ImageGrab

from pc_control.cursor import TEAL
from pc_control.overlay import Overlay, monitors

pytestmark = pytest.mark.desktop
user32 = ctypes.WinDLL("user32")
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND


@pytest.fixture
def overlay():
    o = Overlay()
    yield o
    o.close()


def teal_pixels(x, y):
    grab = ImageGrab.grab((x, y, x + 30, y + 30), all_screens=True).convert("RGB")
    return sum(1 for p in grab.get_flattened_data() if all(abs(a - b) <= 6 for a, b in zip(p, TEAL)))


@pytest.mark.parametrize("index", range(len(monitors())))
def test_cursor_on_each_monitor(overlay, index):
    left, top, right, bottom = monitors()[index]
    x, y = (left + right) // 2, (top + bottom) // 2
    front = user32.GetForegroundWindow()
    before = teal_pixels(x, y)
    overlay.point(x, y, "กำลังทดสอบ")
    time.sleep(0.6)
    assert overlay.position == (x, y)
    assert overlay.hwnd not in (user32.GetForegroundWindow(), user32.WindowFromPoint(wintypes.POINT(x + 6, y + 8)))
    assert user32.GetForegroundWindow() == front
    assert teal_pixels(x, y) == before
    user32.SetWindowDisplayAffinity(wintypes.HWND(overlay.hwnd), 0)
    time.sleep(0.1)
    assert teal_pixels(x, y) > before + 50


def test_fades_away_when_done(overlay):
    overlay.point(500, 500, "ก")
    time.sleep(0.4)
    assert overlay.visible
    overlay.done()
    time.sleep(2.6)
    assert not overlay.visible


def test_calls_return_at_once(overlay):
    started = time.perf_counter()
    for i in range(20):
        overlay.point(100 + i * 10, 100, "ก")
        overlay.toast("เสียง 40%")
    assert time.perf_counter() - started < 0.05

"""Reads and operates the test app. Your mouse does not move."""

import ctypes
import time
from ctypes import wintypes

import pytest

from pc_control.desktop import Desktop
from pc_control.screen import Screen
from tests.desktop_helpers import open_testapp, wait_for

pytestmark = pytest.mark.desktop


@pytest.fixture
def desktop():
    d = Desktop()
    mine = d.front_window()
    yield d
    d.bring_forward(mine)


def find(screen, w, kind, name):
    return next((i for i in screen.items(w.hwnd) if i.kind == kind and i.name == name), None)


def status(screen, w):
    return next(i.name for i in screen.items(w.hwnd) if i.kind == "text" and "pressed" in i.name)


def test_reads_the_test_app(desktop):
    screen = Screen()
    with open_testapp() as w:
        items = screen.items(w.hwnd)
        started = time.perf_counter()
        screen.items(w.hwnd)
        assert time.perf_counter() - started < 1
    kinds = {(i.kind, i.name) for i in items}
    assert {("button", "ส่ง"), ("button", "ลบ"), ("button", ""), ("field", "ข้อความ"), ("checkbox", "Shuffle")} <= kinds
    assert next(i for i in items if i.name == "รหัสผ่าน").password
    assert not next(i for i in items if i.name == "ข้อความ").password
    assert next(i for i in items if i.name == "Shuffle").state == "on"
    assert ("item", "row 1") in kinds and ("item", "row 60") not in kinds
    assert screen.home(w.hwnd) == ""


def test_press_and_click_reach_the_button(desktop):
    screen = Screen()
    before = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(before))
    with open_testapp() as w:
        assert screen.press(find(screen, w, "button", "ลบ"))
        wait_for(lambda: status(screen, w) == "pressed [ลบ]", 3)
        l, t, r, b = next(i for i in screen.items(w.hwnd) if (i.kind, i.name) == ("button", "")).rect
        screen.click(w.hwnd, (l + r) // 2, (t + b) // 2)
        wait_for(lambda: status(screen, w) == "pressed []", 3)
    after = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(after))
    assert abs(after.x - before.x) + abs(after.y - before.y) < 400  # you may be moving it; Nano never jumps there


def test_write_thai(desktop):
    screen = Screen()
    with open_testapp() as w:
        assert screen.set_value(find(screen, w, "field", "ข้อความ"), "น้ำตาล ก๊วยเตี๋ยว")
        wait_for(lambda: find(screen, w, "field", "ข้อความ").value == "น้ำตาล ก๊วยเตี๋ยว", 3)


def test_a_vanished_item_is_not_the_same(desktop):
    screen = Screen()
    with open_testapp() as w:
        button = find(screen, w, "button", "ส่ง")
        assert screen.same(button)
    time.sleep(0.3)
    assert not screen.same(button)
    assert not screen.press(button)


def test_scroll_moves_the_list(desktop):
    screen = Screen()
    with open_testapp() as w:
        assert screen.scroll(w.hwnd, down=True)
        wait_for(lambda: not find(screen, w, "item", "row 1"), 3)

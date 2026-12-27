"""Two copies of the test app: yours in front, and the one Nano works in."""

import ctypes
import time

import pytest

from pc_control.desktop import Desktop
from pc_control.quiet import Quiet
from pc_control.screen import Screen
from tests.desktop_helpers import open_testapp, wait_for

pytestmark = pytest.mark.desktop
user32 = ctypes.windll.user32
NO_ACTIVATE = 0x08000000


@pytest.fixture
def desktop():
    d = Desktop()
    mine = d.front_window()
    yield d
    d.bring_forward(mine)


@pytest.fixture
def quiet(desktop, monkeypatch):
    q = Quiet(desktop)
    monkeypatch.setattr(q, "idle_s", lambda: 60)  # you may be using the PC while this runs
    monkeypatch.setattr(q, "_clicked", lambda: False)
    return q


@pytest.fixture
def two(desktop):
    with open_testapp() as app, open_testapp() as mine:
        assert desktop.bring_forward(mine.hwnd)
        # side by side: a covered Windows Forms button ignores clicks
        user32.SetWindowPos(mine.hwnd, 0, app.rect[0] + 420, app.rect[1], 0, 0, 0x5)
        yield app, mine


@pytest.fixture
def lock_ignored(monkeypatch):
    """Some apps get past the lock, for example when they start another program."""
    monkeypatch.setattr("pc_control.quiet._lock", lambda state: None)


def styled(w):
    return bool(user32.GetWindowLongW(w.hwnd, -20) & NO_ACTIVATE)


def test_front_stays_when_the_other_window_is_pressed(desktop, quiet, two):
    app, mine = two
    screen = Screen()
    button = next(i for i in screen.items(app.hwnd) if i.name == "ลบ")
    x, y = (button.rect[0] + button.rect[2]) // 2, (button.rect[1] + button.rect[3]) // 2
    fronts = set()
    with quiet.hold(app.hwnd):
        assert styled(app)
        screen.click(app.hwnd, x, y)
        for _ in range(20):
            fronts.add(desktop.front_window())
            time.sleep(0.01)
    wait_for(lambda: any(i.name == "pressed [ลบ]" for i in screen.items(app.hwnd)), 3)
    assert fronts == {mine.hwnd} and desktop.front_window() == mine.hwnd
    assert not styled(app)


def test_front_comes_back_when_the_app_takes_it(desktop, quiet, two, lock_ignored):
    app, mine = two
    with quiet.hold(app.hwnd, settle_s=0):
        assert desktop.bring_forward(app.hwnd)
    assert desktop.front_window() == mine.hwnd


def test_a_click_by_the_user_during_hold_is_respected(desktop, quiet, two, lock_ignored, monkeypatch):
    app, _ = two
    clicks = iter([False, True])  # before, during
    monkeypatch.setattr(quiet, "_clicked", lambda: next(clicks))
    with quiet.hold(app.hwnd, settle_s=0.05):
        assert desktop.bring_forward(app.hwnd)
    assert desktop.front_window() == app.hwnd


def test_your_window_comes_back_while_you_type_in_it(desktop, quiet, two, lock_ignored, monkeypatch):
    app, mine = two
    monkeypatch.setattr(quiet, "idle_s", lambda: 0)
    with quiet.hold(app.hwnd, settle_s=0.05):
        assert desktop.bring_forward(app.hwnd)
    assert desktop.front_window() == mine.hwnd


def test_borrow_gives_the_front_back(desktop, quiet, two):
    app, mine = two
    with quiet.borrow(app.hwnd) as ok:
        assert ok and desktop.front_window() == app.hwnd
    assert desktop.front_window() == mine.hwnd


def test_borrow_leaves_the_front_to_you_when_you_chose_one(desktop, quiet, two, monkeypatch):
    app, mine = two
    with open_testapp() as third:
        desktop.bring_forward(mine.hwnd)
        with quiet.borrow(app.hwnd):
            desktop.bring_forward(third.hwnd)
        assert desktop.front_window() == third.hwnd
        desktop.bring_forward(mine.hwnd)
        monkeypatch.setattr(quiet, "_clicked", lambda: True)
        with quiet.borrow(app.hwnd):
            pass
        assert desktop.front_window() == app.hwnd


def test_covered_only_when_nothing_shows(desktop, quiet, two):
    app, mine = two
    l, t = app.rect[:2]
    move = lambda x, y: user32.SetWindowPos(mine.hwnd, 0, x, y, 0, 0, 0x5)  # noqa: E731
    move(l + 60, t)
    assert not quiet.covered(app.hwnd)
    move(l, t)
    assert quiet.covered(app.hwnd) and not quiet.covered(mine.hwnd)
    user32.ShowWindow(mine.hwnd, 6)
    assert quiet.covered(mine.hwnd)


def test_style_is_restored_after_an_error(quiet, two):
    app, _ = two
    with pytest.raises(RuntimeError), quiet.hold(app.hwnd):
        raise RuntimeError
    assert not styled(app)

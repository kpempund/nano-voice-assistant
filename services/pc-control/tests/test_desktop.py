"""Real windows, using the test app only. Restores the window you had in front."""

import ctypes

import pytest

from pc_control.apps import Start
from pc_control.desktop import Desktop
from tests.desktop_helpers import PROCESS, open_testapp, wait_for

pytestmark = pytest.mark.desktop
user32 = ctypes.windll.user32


@pytest.fixture
def desktop():
    d = Desktop()
    mine = user32.GetForegroundWindow()
    yield d
    d.bring_forward(mine)


def test_comes_forward_every_time(desktop):
    with open_testapp() as a, open_testapp() as b:
        for _ in range(5):
            for w in (a, b):
                assert desktop.bring_forward(w.hwnd)
                assert user32.GetForegroundWindow() == w.hwnd
        assert desktop.front_process() == PROCESS
        assert [w.hwnd for w in desktop.windows(PROCESS)][:2] == [b.hwnd, a.hwnd]  # last used first


def test_a_minimised_window_comes_back_the_same_size(desktop):
    with open_testapp() as w:
        user32.ShowWindow(w.hwnd, 6)
        small = wait_for(lambda: next((x for x in desktop.windows(PROCESS) if x.hwnd == w.hwnd and x.minimised), None))
        assert desktop.bring_forward(small.hwnd)
        back = next(x for x in desktop.windows(PROCESS) if x.hwnd == w.hwnd)
        assert (back.minimised, back.rect) == (False, w.rect)


def test_a_maximised_window_stays_maximised(desktop):
    with open_testapp() as w:
        user32.ShowWindow(w.hwnd, 3)
        user32.ShowWindow(w.hwnd, 6)
        assert desktop.bring_forward(w.hwnd)
        assert user32.IsZoomed(w.hwnd)


def test_an_ordinary_window_is_not_admin(desktop):
    with open_testapp() as w:
        assert desktop.is_admin(w.hwnd) is False


def test_a_missing_program_is_reported(desktop):
    with pytest.raises(FileNotFoundError):
        desktop.start(Start(exe=r"C:\nowhere\nothing.exe"))
    with pytest.raises(FileNotFoundError):
        desktop.start(Start(aumid="No.Such_app!App"))

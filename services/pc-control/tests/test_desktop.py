"""Real windows, using the test app only. Restores the window you had in front."""

import ctypes
import sys
from pathlib import Path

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


@pytest.fixture(params=["ApplicationFrameWindow", "Windows.UI.Core.CoreWindow"])
def store_window(request):
    """A window like the two a Store app has, in this process."""
    class WndClass(ctypes.Structure):
        _fields_ = [("style", ctypes.c_uint), ("proc", ctypes.c_void_p), ("extra", ctypes.c_int * 2),
                    ("instance", ctypes.c_void_p), ("icon", ctypes.c_void_p), ("cursor", ctypes.c_void_p),
                    ("brush", ctypes.c_void_p), ("menu", ctypes.c_wchar_p), ("name", ctypes.c_wchar_p)]
    lib = ctypes.WinDLL("user32")
    lib.CreateWindowExW.restype = ctypes.c_void_p
    lib.CreateWindowExW.argtypes = [ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, *[ctypes.c_int] * 4,
                                    *[ctypes.c_void_p] * 4]
    lib.DestroyWindow.argtypes = [ctypes.c_void_p]
    kind = WndClass(proc=ctypes.cast(lib.DefWindowProcW, ctypes.c_void_p), name=request.param)
    assert lib.RegisterClassW(ctypes.byref(kind))
    hwnd = lib.CreateWindowExW(0x08000000, kind.name, "Nano test", 0x90000000, 0, 0, 300, 200, None, None, None, None)
    yield hwnd
    lib.DestroyWindow(hwnd)
    lib.UnregisterClassW(kind.name, None)


def test_a_store_app_that_was_closed_has_no_window(desktop, store_window):
    """Windows keeps its windows, hidden, and refuses to bring it forward."""
    mine = Path(sys.executable).name
    # a venv's python starts another one
    names = {mine, "python.exe"}
    listed = lambda: any(w.hwnd == store_window for n in names for w in desktop.windows(n))  # noqa: E731
    assert listed()
    hide = ctypes.c_int(1)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(store_window), 13, ctypes.byref(hide), 4)
    assert not listed()

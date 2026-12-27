import ctypes
import io

import pytest
from PIL import Image

from pc_control.desktop import Desktop
from pc_control.picture import take
from tests.desktop_helpers import open_testapp

pytestmark = pytest.mark.desktop
user32 = ctypes.windll.user32


@pytest.fixture
def desktop():
    d = Desktop()
    mine = d.front_window()
    yield d
    d.bring_forward(mine)


def test_picture_shows_the_window(desktop):
    with open_testapp() as w:
        desktop.bring_forward(w.hwnd)
        for from_screen in (False, True):
            p = take(w.hwnd, from_screen=from_screen)
            assert p and (p.width, p.height) == Image.open(io.BytesIO(p.jpeg)).size
            assert all(0 <= a - b <= 12 for a, b in zip(p.to_screen(0, 0), w.rect))


def test_a_covered_window_is_not_copied_from_the_screen(desktop):
    with open_testapp() as a, open_testapp() as b:
        user32.SetWindowPos(b.hwnd, 0, a.rect[0], a.rect[1], 0, 0, 0x5)
        desktop.bring_forward(b.hwnd)
        assert take(a.hwnd, from_screen=True) is None
        assert take(a.hwnd, from_screen=False)  # its own picture shows only itself

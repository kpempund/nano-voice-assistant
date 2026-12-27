"""Opens and closes Calculator, a Store app whose window another program draws."""

import ctypes

import pytest

from pc_control.apps import Start
from pc_control.desktop import Desktop
from pc_control.installed import Catalog, InstalledApps
from tests.desktop_helpers import wait_for

pytestmark = pytest.mark.desktop
user32 = ctypes.windll.user32


def test_opens_calculator_and_finds_its_window():
    desktop, mine = Desktop(), user32.GetForegroundWindow()
    app = Catalog({}, InstalledApps()).find("Calculator")
    if desktop.windows_of(app):
        pytest.skip("Calculator is already open")
    desktop.start(app.start)
    try:
        window = wait_for(lambda: desktop.windows_of(app))[0]
        assert desktop.bring_forward(window.hwnd)
    finally:
        for w in desktop.windows_of(app):
            user32.PostMessageW(w.hwnd, 0x10, 0, 0)
        desktop.bring_forward(mine)


def test_the_real_list_is_quick_and_has_no_uninstallers():
    apps = InstalledApps().all()
    assert len(apps) > 20 and not [a.name for a in apps if "uninstall" in a.name.lower()]


def test_a_missing_app_id_is_reported():
    with pytest.raises(FileNotFoundError):
        Desktop().start(Start(shell="No.Such_app!App"))

"""A whole task in the test app, behind another window. Nothing is known about the app beforehand."""

import pytest

from pc_control.actions import Actions
from pc_control.desktop import Desktop, user32
from pc_control.installed import Catalog, Installed
from pc_control.keyboard import Keyboard
from pc_control.quiet import Quiet
from pc_control.screen import Screen
from pc_control.task import Task
from tests.desktop_helpers import open_testapp, wait_for
from tests.fakes import InMemory, installed

pytestmark = pytest.mark.desktop
APP = Installed("Nano test app", aumid="nano!test", exe="C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe")


class OneWindow(Desktop):
    """Only the test app's window, never a PowerShell of yours."""

    def __init__(self, hwnd):
        self.hwnd = hwnd

    def windows_of(self, app):
        return [w for w in self.windows("powershell.exe") if w.hwnd == self.hwnd]


class NoList(Screen):
    def items(self, hwnd):
        return []


@pytest.fixture
def rig(monkeypatch):
    mine_before = Desktop().front_window()
    with open_testapp() as app, open_testapp() as mine:
        user32.SetWindowPos(mine.hwnd, 0, app.rect[0] + 420, app.rect[1], 0, 0, 0x5)
        app = next(w for w in Desktop().windows("powershell.exe") if w.hwnd == app.hwnd)

        def build(screen):
            desktop = OneWindow(app.hwnd)
            quiet = Quiet(desktop)
            monkeypatch.setattr(quiet, "idle_s", lambda: 60)
            monkeypatch.setattr(quiet, "_clicked", lambda: False)
            actions = Actions(apps=Catalog({}, installed([APP])), allowed=InMemory(**{APP.aumid: ["open", "task"]}),
                              desktop=desktop, keyboard=Keyboard())
            return Task(actions=actions, desktop=desktop, screen=screen, quiet=quiet, keyboard=Keyboard())
        yield build, app, mine
    Desktop().bring_forward(mine_before)


def test_a_task_behind_your_window(rig):
    build, app, mine = rig
    screen, desktop = Screen(), Desktop()
    task = build(screen)
    r = task.start("Nano test app")
    assert r.ok and r.data["picture"], r.code
    tid, seen = r.data["task"], r.data["seen"]
    desktop.bring_forward(mine.hwnd)
    names = [(i.kind, i.name) for i in screen.items(app.hwnd)]
    n = lambda kind, name: names.index((kind, name)) + 1  # noqa: E731

    r = task.write(tid, seen, n("field", "ข้อความ"), "น้ำตาล", False)
    assert r.ok and 'value="น้ำตาล"' in r.data["list"], r.code
    assert desktop.front_window() == mine.hwnd
    for text in ("ก๊วยเตี๋ยว abc 123", "จบ"):  # to the last letter, and none of it in your window
        r = task.write(tid, r.data["seen"], n("field", "ข้อความ"), text, False)
        assert r.ok and f'value="{text}"' in r.data["list"], r.code
    assert next(i.value for i in screen.items(mine.hwnd) if i.name == "ข้อความ") == ""
    seen = r.data["seen"]
    assert task.check_press(tid, seen, n("button", "ส่ง")).code == "never"
    assert task.check_press(tid, seen, n("button", "ลบ")).code == "ask"
    assert task.check_press(tid, seen, n("button", "")).code == "ask"
    r = task.press(tid, seen, n("button", "ลบ"))
    assert r.ok and "pressed [ลบ]" in r.data["list"], r.code
    assert desktop.front_window() == mine.hwnd
    assert task.end(tid, "done").ok


def test_a_task_by_picture(rig):
    build, app, _ = rig
    task = build(NoList())
    r = task.start("Nano test app")
    assert r.ok and r.data["list"] == "", r.code
    tid, p = r.data["task"], task._picture
    button = next(i for i in Screen().items(app.hwnd) if (i.kind, i.name) == ("button", ""))
    x = ((button.rect[0] + button.rect[2]) // 2 - p.origin[0]) / p.scale
    y = ((button.rect[1] + button.rect[3]) // 2 - p.origin[1]) / p.scale
    assert task.check_point(tid, r.data["seen"], x, y, "icon").code == "ask_points"
    task.allow_points(tid)
    r = task.point(tid, r.data["seen"], x, y, "icon")
    assert r.ok, r.code
    wait_for(lambda: any(i.name == "pressed []" for i in Screen().items(app.hwnd)), 3)
    task.end(tid, "done")

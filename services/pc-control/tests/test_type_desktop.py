"""Types into the test app for real."""

import ctypes
import time

import pytest

from pc_control.actions import Actions
from pc_control.desktop import Desktop
from pc_control.installed import Catalog
from pc_control.keyboard import Keyboard
from pc_control.stop import StopFlag
from tests.fakes import InMemory, installed
from tests.desktop_helpers import TESTAPP, open_testapp, wait_for

pytestmark = pytest.mark.desktop

PHRASES = [
    "สวัสดีครับ", "ทดสอบภาษาไทย", "น้ำตาลหวานๆ", "ก๊วยเตี๋ยวเรือ", "ฉันรักเธอที่สุด",
    "ปรับปรุงระบบให้ดีขึ้น", "เพลงช้าๆ ฟังสบาย", "Bodyslam คราม", "ผู้ใหญ่บ้านกับลูกน้อง", "วันนี้ 25 ธันวาคม",
    "ก็ได้นะ", "ญี่ปุ่นกับเกาหลี", "ฤดูร้อน", "ศิลปะและวัฒนธรรม", "ใครๆ ก็รู้", "แม่น้ำเจ้าพระยา",
    "1,000 บาท!", "โอ้โห สุดยอด 🎵", "ทำไมถึงไม่มา?", "ซื้อของที่ตลาด",
]


@pytest.fixture
def act():
    desktop = Desktop()
    mine = ctypes.windll.user32.GetForegroundWindow()
    yield Actions(apps=Catalog({"testapp": TESTAPP}, installed()), allowed=InMemory(testapp=["open", "task"]), desktop=desktop, keyboard=Keyboard(), stop=StopFlag())
    desktop.bring_forward(mine)


def test_twenty_thai_phrases_arrive_intact(act, tmp_path):
    out = tmp_path / "typed.txt"
    want = ""
    with open_testapp(out=out):
        for phrase in PHRASES:
            r = act.type_text("testapp", phrase)
            assert r.ok, (r, act._desktop.front_process(), act._desktop.focus())
            want += phrase
            wait_for(lambda: out.exists() and out.read_text("utf-8") == want + "\0", 3)


def test_a_long_text_is_quick_and_intact(act, tmp_path):
    out = tmp_path / "typed.txt"
    text = ("ผู้ใหญ่บ้านกับลูกน้อง " * 50)[:1000].strip()
    with open_testapp(out=out):
        started = time.monotonic()
        assert act.type_text("testapp", text).ok
        assert time.monotonic() - started < 10
        wait_for(lambda: out.read_text("utf-8") == text + "\0", 5)


@pytest.mark.parametrize("focus,code", [("password", "password_field"), ("button", "no_text_field")])
def test_refuses_other_fields(act, tmp_path, focus, code):
    out = tmp_path / "typed.txt"
    with open_testapp(focus=focus, out=out):
        assert act.type_text("testapp", "ความลับ").code == code
        time.sleep(0.3)
    assert not out.exists()

import pytest

from pc_control.actions import clean_text
from pc_control.desktop import Focus
from pc_control.stop import StopFlag
from tests.fakes import FakeDesktop, FakeKeyboard, actions, ready


def type_into(text, *, app="vscode", keyboard=None, stop=None, **desktop):
    k = keyboard or FakeKeyboard()
    d = ready("Code.exe", keyboard=k, **desktop)
    return actions(keyboard=k, desktop=d, stop=stop).type_text(app, text), k


def test_line_breaks_tabs_and_control_characters_never_reach_the_app():
    assert clean_text("บรรทัดหนึ่ง\r\nสอง\tสาม\x1b\x08 จบ\u2028") == "บรรทัดหนึ่ง สอง สาม จบ"


def test_joined_emoji_survive_cleaning():
    assert clean_text("👨‍👩‍👧 ok") == "👨‍👩‍👧 ok"


def test_types_thai_and_emoji_unchanged():
    text = ("ผู้ใหญ่บ้าน ก๊วยเตี๋ยว 🎵 " * 5).strip()
    r, k = type_into(text)
    assert r.ok and "".join(k.sent) == text
    assert r.data == {"app": "VS Code", "typed": len(text)}


@pytest.mark.parametrize("focus,code", [
    (Focus("Code.exe", editable=True, password=True), "password_field"),
    (Focus("Code.exe", editable=False, password=True), "password_field"),
    (Focus("Code.exe", editable=False, password=False), "no_text_field"),
    (Focus("chrome.exe", editable=True, password=False), "no_text_field"),
    (None, "no_text_field"),
])
def test_types_only_into_a_plain_field_of_that_app(focus, code):
    r, k = type_into("x", focus=focus)
    assert (r.code, k.sent) == (code, [])


def test_stops_when_another_window_comes_forward():
    r, k = type_into("ก" * 100, front_changes_after_chunks=2)
    assert (r.code, r.data["typed"], len(k.sent)) == ("window_changed", 40, 2)


def test_stops_when_the_focus_moves_to_a_password_field():
    k = FakeKeyboard()
    d = ready("Code.exe", keyboard=k)
    k.on_send = lambda: setattr(d, "_focus", Focus("Code.exe", editable=True, password=True))
    r = actions(keyboard=k, desktop=d).type_text("vscode", "ก" * 100)
    assert (r.code, r.data["typed"]) == ("password_field", 20)


def test_stop_ends_the_typing():
    stop = StopFlag()
    k = FakeKeyboard()
    d = ready("Code.exe", keyboard=k)
    k.on_send = stop.set
    r = actions(keyboard=k, desktop=d, stop=stop).type_text("vscode", "ก" * 100)
    assert (r.code, r.data["typed"]) == ("stopped", 20)


def test_cancel_is_a_stop():
    k = FakeKeyboard()
    d = ready("Code.exe", keyboard=k)
    a = actions(keyboard=k, desktop=d)
    k.on_send = a.cancel
    assert a.type_text("vscode", "ก" * 100).code == "stopped"


def test_a_stop_from_before_does_not_block_the_next():
    stop = StopFlag()
    stop.set()
    assert type_into("ก", stop=stop)[0].ok


def test_waits_for_the_talk_key_then_types():
    assert type_into("ก", keyboard=FakeKeyboard(modifiers_released_after=0.4))[0].ok


def test_a_key_held_for_over_a_second_refuses():
    r, k = type_into("ก", keyboard=FakeKeyboard(modifiers_released_after=5))
    assert (r.code, k.sent) == ("keys_held", [])


def test_windows_blocking_the_keys_is_a_failure():
    r, _ = type_into("ก", keyboard=FakeKeyboard(blocked=True))
    assert (r.ok, r.code, r.data["typed"]) == (False, "failed", 0)


@pytest.mark.parametrize("app,text,code", [
    ("chrome", "ก", "cannot_type"), ("docker", "ก", "cannot_type"), ("powershell", "ก", "unknown_app"),
    ("vscode", "ก" * 1001, "too_long"), ("vscode", " \n ", "empty")])
def test_refusals_touch_nothing(app, text, code):
    k, d = FakeKeyboard(), FakeDesktop()
    assert actions(keyboard=k, desktop=d).type_text(app, text).code == code
    assert (k.sent, d.calls) == ([], [])


def test_a_thousand_characters_are_allowed():
    assert type_into("ก" * 1000)[0].data["typed"] == 1000


def test_does_not_start_an_app_that_is_not_running():
    d = FakeDesktop()
    assert actions(keyboard=FakeKeyboard(), desktop=d).type_text("vscode", "ก").code == "not_running"
    assert d.started == []


def test_admin_windows_and_refused_fronts_get_nothing():
    for change, code in (({"admin": {1}}, "admin_window"), ({"refuses_front": True}, "front_refused")):
        k, d = FakeKeyboard(), ready("Code.exe")
        for name, value in change.items():
            setattr(d, name, value)
        assert actions(keyboard=k, desktop=d).type_text("vscode", "ก").code == code
        assert k.sent == []


def test_stops_when_another_window_of_the_same_app_comes_forward():
    k = FakeKeyboard()
    d = ready("Code.exe", keyboard=k)
    k.on_send = lambda: setattr(d, "front_hwnd", 9)
    r = actions(keyboard=k, desktop=d).type_text("vscode", "ก" * 100)
    assert (r.code, r.data["typed"], len(k.sent)) == ("window_changed", 20, 1)


def test_a_key_pressed_midway_is_waited_for():
    k = FakeKeyboard()
    d = ready("Code.exe", keyboard=k)
    held = []

    def press():
        if not held:
            held.append(True)
            k.released_after = d.clock.now + 0.4

    k.on_send = press
    r = actions(keyboard=k, desktop=d).type_text("vscode", "ก" * 60)
    assert r.ok and d.clock.now >= 0.4


def test_a_key_held_midway_stops_the_typing():
    k = FakeKeyboard()
    d = ready("Code.exe", keyboard=k)
    k.on_send = lambda: setattr(k, "released_after", 99)
    r = actions(keyboard=k, desktop=d).type_text("vscode", "ก" * 60)
    assert (r.code, r.data["typed"], len(k.sent)) == ("keys_held", 20, 1)

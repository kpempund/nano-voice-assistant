import logging
from contextlib import contextmanager

import pytest

from pc_control.actions import Actions
from pc_control.desktop import Focus
from pc_control.installed import Catalog, Installed
from pc_control.screen import Item
from pc_control.task import Task
from tests.fakes import APPS, FakeClock, FakeCursor, FakeDesktop, FakeKeyboard, FakeQuiet, FakeScreen, InMemory, installed

PROCESS = {"spotify": "Spotify.exe", "discord": "Discord.exe", "line": "LINE.exe", "notes": "notes.exe"}
NOTES = Installed("Notes", aumid="notes!app", exe="C:\\Notes\\notes.exe")
AT = (100, 100, 200, 140)
FILLER = [Item("button", f"Tool {i}", rect=(300, 10 * i, 340, 10 * i + 8)) for i in range(1, 6)]


def button(name, **kw):
    return Item("button", name, rect=AT, **kw)


def box(name, **kw):
    return Item("field", name, rect=AT, **kw)


class Rig:
    """A task in one app, with yours (chrome) in front of it."""

    def __init__(self, *items, app="spotify", hints=True, filler=True, covered=False, idle=60.0, picture="red", **desktop):
        self.app = app
        known = APPS if hints else {}
        listed = [Installed(n, aumid=f"{n}!app", exe=f"C:\\{n}\\{PROCESS[n.lower()]}")
                  for n in ("Spotify", "Discord", "LINE")]
        self.allowed = InMemory(**{"notes!app": ["open", "task"]})
        if not hints:
            self.allowed._apps |= {a.aumid: ["open", "task"] for a in listed}
        self.desktop = FakeDesktop(windows={PROCESS[app]: [7], "chrome.exe": [9]}, **desktop)
        self.clock = self.desktop.clock
        self.screen = FakeScreen([*items, *(FILLER if filler else [])], colour=picture)
        self.quiet = FakeQuiet(self.desktop, idle=idle, covered=covered)
        self.keyboard, self.cursor = FakeKeyboard(), FakeCursor()
        self.actions = Actions(apps=Catalog(known, installed([NOTES, *listed])), allowed=self.allowed, desktop=self.desktop,
                               keyboard=self.keyboard, clock=self.clock, sleep=self.clock.sleep)
        self.task = Task(actions=self.actions, desktop=self.desktop, screen=self.screen, quiet=self.quiet,
                         keyboard=self.keyboard, cursor=self.cursor, take=self.screen.picture,
                         clock=self.clock, sleep=self.clock.sleep)
        self.desktop._focus = Focus(PROCESS[app], editable=True, password=False)

    def start(self, *, away=True):
        r = self.task.start(self.app)
        self.id, self.seen = r.data.get("task"), r.data.get("seen")
        if away:
            self.look_away()
        return r

    def look_away(self):
        self.desktop.front, self.desktop.front_hwnd = "chrome.exe", 9
        self.desktop.fronted.clear()

    def do(self, call, *args):
        while (r := getattr(self.task, call)(self.id, self.seen, *args)).data.get("wait"):  # as the server does
            self.task._sleep(0.2)
        self.seen = r.data.get("seen", self.seen)
        return r


def started(*items, **kw):
    away = kw.pop("away", True)
    rig = Rig(*items, **kw)
    assert rig.start(away=away).ok
    return rig


# starting


def test_start_opens_and_lists():
    rig = Rig(button("Search"))
    r = rig.start(away=False)
    assert r.ok and r.data["app"] == "Spotify" and r.data["seen"] == 1 and r.data["task"]
    assert r.data["list"].startswith('[1] button "Search"')
    assert r.data["picture"]["width"] == 800 and r.data["picture"]["jpeg_b64"]
    assert rig.desktop.fronted == [7]


def test_an_app_not_allowed_yet_needs_an_ok():
    rig = Rig(app="notes")
    rig.allowed._apps.clear()
    assert (rig.start().code, rig.desktop.fronted) == ("needs_ok", [])


def test_a_window_of_a_never_app_is_refused():
    rig = Rig()
    rig.desktop.program = lambda hwnd: "C:\\Windows\\System32\\cmd.exe"
    assert rig.start().code == "never_app" and rig.screen.reads == 0


def test_a_window_of_a_never_app_that_opens_later_is_refused():
    rig = started(button("Terminal"))
    rig.desktop.program = lambda hwnd: "cmd.exe" if hwnd == 8 else ""
    rig.screen.on_act = lambda: rig.desktop.open["Spotify.exe"].insert(0, 8)
    assert rig.do("press", 1).code == "never_app"


def test_a_second_task_is_busy_until_the_first_ends():
    rig = started()
    assert rig.task.start("discord").code == "busy"
    rig.task.end(rig.id, "done")
    assert rig.task.start("spotify").ok


def test_a_dialog_of_the_app_is_read_and_its_other_windows_are_not():
    rig = Rig(button("Open"))
    rig.desktop.open["Spotify.exe"] = [7, 6]
    read = []
    items = rig.screen.items
    rig.screen.items = lambda hwnd: read.append(hwnd) or items(hwnd)
    rig.start()
    rig.desktop.open["Spotify.exe"] = [6, 7]
    rig.task.look(rig.id)
    assert set(read) == {7}
    rig.desktop.open["Spotify.exe"] = [8, 6, 7]
    rig.task.look(rig.id)
    assert read[-1] == 8


def test_a_closed_app_is_told():
    rig = started(button("Exit"))
    rig.screen.on_act = rig.desktop.open.clear
    assert rig.do("press", 1).code == "app_closed"


# by list


def test_press_gives_the_new_list():
    rig = started(button("Next"))
    rig.screen.on_act = lambda: rig.screen.shows.insert(0, button("New"))
    r = rig.do("press", 1)
    assert r.ok and r.data["seen"] == 2 and r.data["list"].startswith('[1] button "New"')
    assert rig.screen.pressed == ["Next"] and rig.quiet.used == ["hold"] and rig.desktop.fronted == []


def test_an_old_list_is_refused():
    rig = started(button("Next"))
    assert rig.task.look(rig.id).data["seen"] == 2
    r = rig.task.press(rig.id, 1, 1)
    assert (r.code, r.data["seen"], rig.screen.pressed) == ("stale", 3, []) and r.data["list"]


def test_a_changed_button_is_refused():
    rig = started(button("Next"))
    rig.screen.gone.append("Next")
    assert (rig.do("press", 1).code, rig.screen.pressed) == ("stale", [])


@pytest.mark.parametrize("n", [0, -1, 2, 99])
def test_only_numbers_of_things_that_can_be_pressed(n):
    rig = started(button("Next"), Item("text", "hello"))
    assert (rig.do("press", n).code, rig.screen.pressed) == ("bad_number", [])


@pytest.mark.parametrize("hints", [True, False])
def test_never_is_refused_even_when_approved(hints):
    rig = started(button("ส่ง"), box("ข้อความ"), app="line", hints=hints)
    assert rig.do("check_press", 1).code == "never"
    assert (rig.do("press", 1).code, rig.screen.pressed) == ("never", [])


@pytest.mark.parametrize("hints", [True, False])
def test_ask_names_the_button(hints):
    rig = started(button("ลบ"), hints=hints)
    r = rig.do("check_press", 1)
    assert (r.code, r.data["name"], r.data["app"], rig.screen.pressed) == ("ask", "ลบ", "Spotify", [])
    rig.task.waiting(rig.id)
    assert rig.cursor.shown[-1] == ("wait", 150, 120, "รอยืนยันที่หน้า Nano")
    assert rig.do("press", 1).ok and rig.screen.pressed == ["ลบ"]


def test_the_cursor_shows_each_step_and_a_covered_app_gets_a_label():
    rig = started(button("Next"))
    rig.do("press", 1)
    assert ("point", 150, 120, "กด Next") in rig.cursor.shown and ("tap",) in rig.cursor.shown
    rig.quiet.is_covered = True
    rig.cursor.shown.clear()
    rig.do("press", 1)
    assert ("toast", "กด Next") in rig.cursor.shown and not [s for s in rig.cursor.shown if s[0] == "point"]


def test_scroll():
    rig = started(button("Next"))
    r = rig.do("scroll", True)
    assert r.ok and rig.screen.scrolled == [True] and r.data["note"] == "nothing changed"


def test_waits_until_the_app_is_still():
    rig = started(button("Next"))
    began = rig.clock.now
    names = iter(range(100))
    rig.screen.items = lambda hwnd: [button(f"n{next(names)}"), *FILLER]
    assert rig.do("press", 1).ok
    assert 1.5 <= rig.clock.now - began <= 2.5


# by picture


def picture_only(**kw):
    rig = started(filler=False, app="notes", away=False, **kw)
    return rig


def test_an_app_without_controls_goes_by_picture():
    rig = picture_only()
    assert rig.do("check_point", 10, 20, "OK").code == "ask_points"
    rig.task.allow_points(rig.id)
    rig.screen.on_act = lambda: setattr(rig.screen, "colour", "blue")
    r = rig.do("point", 10, 20, "OK")
    assert r.ok and rig.screen.clicked == [(10, 20)] and "note" not in r.data


def test_no_list_and_no_picture():
    rig = Rig(filler=False, app="notes", picture=None)
    assert rig.start().code == "no_picture"
    assert rig.task.start("notes").code == "no_picture"  # and not busy


def test_points_ask_once_per_task():
    rig = picture_only()
    assert rig.do("point", 10, 20, "OK").code == "ask_points" and rig.screen.clicked == []
    rig.task.allow_points(rig.id)
    assert rig.do("point", 10, 20, "OK").data["note"] == "nothing changed"
    assert rig.do("check_point", 10, 30, "Next").code == "ok"
    rig.task.end(rig.id, "done")
    rig.start(away=False)
    assert rig.do("check_point", 10, 30, "Next").code == "ask_points"


def test_a_risky_name_asks_again():
    rig = picture_only()
    rig.task.allow_points(rig.id)
    r = rig.do("check_point", 10, 20, "Delete container")
    assert (r.code, r.data["name"]) == ("ask", "Delete container")
    assert rig.do("check_point", 10, 20, "").code == "ask"


def test_a_point_on_a_listed_button_follows_its_real_name():
    rig = started(button("ลบ"))
    r = rig.do("check_point", 150, 120, "OK")
    assert (r.code, r.data["name"]) == ("ask", "ลบ")
    assert rig.do("point", 150, 120, "OK").ok
    assert rig.screen.pressed == ["ลบ"] and rig.screen.clicked == []


def test_a_risky_stated_name_counts_on_a_harmless_listed_one():
    rig = started(Item("item", "Song", rect=AT))
    r = rig.do("check_point", 150, 120, "Delete")
    assert (r.code, r.data["name"]) == ("ask", "Delete")


@pytest.mark.parametrize("x,y", [(-1, 5), (5, 601), (900, 5)])
def test_points_outside_the_picture(x, y):
    rig = picture_only()
    rig.task.allow_points(rig.id)
    assert (rig.do("point", x, y, "OK").code, rig.screen.clicked) == ("bad_number", [])


def test_a_picture_that_changed_since_is_looked_at_again():
    rig = picture_only()
    rig.task.allow_points(rig.id)
    rig.screen.colour = "blue"
    assert (rig.do("point", 10, 20, "OK").code, rig.screen.clicked) == ("stale", [])


def test_by_picture_it_waits_when_you_switch_away():
    rig = picture_only()
    rig.task.allow_points(rig.id)
    rig.look_away()
    sleep = rig.clock.sleep

    def come_back(seconds):
        sleep(seconds)
        if rig.clock.now > 30:
            rig.desktop.front, rig.desktop.front_hwnd = "notes.exe", 7
    rig.task._sleep = come_back
    assert rig.do("point", 10, 20, "OK").ok and rig.clock.now > 30
    rig.look_away()
    rig.task._sleep, began = sleep, rig.clock.now
    assert rig.do("point", 10, 20, "OK").code == "app_behind"
    assert 60 <= rig.clock.now - began < 62 and len(rig.screen.clicked) == 1


def test_pointing_in_an_app_with_a_list_brings_it_forward():
    rig = started(button("Next"))
    rig.task.allow_points(rig.id)
    assert rig.desktop.fronted == [7]
    assert rig.do("point", 500, 500, "Album").ok and rig.screen.clicked == [(500, 500)]


# writing


@pytest.mark.parametrize("name", ["Terminal 1, bash", "terminal"])
def test_a_terminal_panel_is_refused(name):
    rig = started(box(name), app="notes")
    assert rig.do("write", 1, "ls", False).code == "never" and rig.keyboard.sent == []


def test_enter_is_refused_in_a_message_box():
    rig = started(box("Message #general"), app="notes")
    assert rig.do("check_write", 1, "x", True).code == "never"
    assert (rig.do("write", 1, "x", True).code, rig.screen.entered) == ("never", 0)
    assert rig.do("write", 1, "x", False).ok


def test_enter_runs_a_search_and_asks_elsewhere():
    rig = started(box("ค้นหา"), box("Rename"), app="notes")
    assert rig.do("write", 1, "เพลง", True).ok and rig.screen.entered == 1
    r = rig.do("check_write", 2, "x", True)
    assert (r.code, r.data["name"], r.data["enter"], r.data["replace"]) == ("ask", "Rename", True, False)


def test_other_text_is_not_replaced_without_asking():
    rig = started(box("Title", value="Old"), app="notes")
    r = rig.do("check_write", 1, "New", False)
    assert (r.code, r.data["replace"], r.data["enter"]) == ("ask", True, False)
    assert rig.do("write", 1, "New", False).ok  # after your yes
    assert rig.screen.values == [("Title", "")] and rig.keyboard.sent == ["New"]


@pytest.mark.parametrize("hints", [True, False])
def test_a_draft_of_yours_is_left_alone(hints):
    rig = started(box("ข้อความ", value="สวัสดี"), app="line", hints=hints)
    assert rig.do("check_write", 1, "x", False).code == "has_draft"
    assert rig.do("write", 1, "x", False).code == "has_draft"
    assert rig.screen.values == [] and rig.keyboard.sent == []


@pytest.mark.parametrize("value", ["ข้อความ", "", "\n", "\ufeff"])
def test_a_placeholder_is_not_a_draft(value):
    rig = started(box("ข้อความ", value=value), app="line")
    assert rig.do("write", 1, "ดีจ้า", False).ok


def test_its_own_text_can_be_replaced():
    rig = started(box("ข้อความ"), app="line")
    assert rig.do("write", 1, "ดีจ้า", False).ok
    rig.screen.shows[0] = box("ข้อความ", value="ดีจ้า\n")
    rig.task.look(rig.id)
    rig.seen += 1
    assert rig.do("write", 1, "หวัดดี", False).ok


def test_line_breaks_never_reach_the_app():
    rig = started(box("ข้อความ"), app="line")
    rig.do("write", 1, "a\nb", False)
    assert rig.screen.values == [("ข้อความ", "a b")]


def test_quiet_writing_never_brings_the_app_forward():
    rig = started(box("ค้นหา"))
    assert rig.do("write", 1, "เพลง", False).ok
    assert rig.screen.clicked == [(150, 120)] and rig.screen.values == [("ค้นหา", "เพลง")]
    assert rig.quiet.used == ["hold"] and rig.desktop.fronted == [] and rig.keyboard.sent == []


def test_a_covered_app_is_borrowed_for_writing():
    rig = started(box("ค้นหา"), covered=True)
    assert rig.do("write", 1, "เพลง", False).ok
    assert rig.quiet.used == ["borrow"] and rig.keyboard.sent == ["เพลง"]


def test_without_a_hint_it_is_typed_in_front_and_given_back():
    rig = started(box("ค้นหา"), hints=False)
    assert rig.do("write", 1, "เพลง", False).ok
    assert rig.screen.focused == ["ค้นหา"] and rig.keyboard.sent == ["เพลง"]
    assert rig.desktop.fronted == [7] and rig.desktop.front == "chrome.exe"


def test_never_types_into_another_field_than_the_one_meant():
    rig = started(box("Search"), app="notes")
    rig.desktop._focus = Focus("notes.exe", editable=True, password=False, rect=(400, 400, 500, 430))
    assert (rig.do("write", 1, "x", False).code, rig.keyboard.sent) == ("no_text_field", [])
    assert rig.screen.clicked == [(150, 120)]  # it tried a click too


def test_waits_while_you_type_then_gives_up():
    rig = started(box("Search"), app="notes", idle=0)
    began = rig.clock.now
    assert rig.do("write", 1, "x", False).code == "user_busy"
    assert 10 <= rig.clock.now - began < 11 and rig.desktop.fronted == [] and rig.keyboard.sent == []


def test_a_password_field_is_refused():
    rig = started(box("PIN", password=True), app="notes")
    assert rig.do("write", 1, "1234", False).code == "password_field"
    rig = started(box("Search"), app="notes")
    rig.desktop._focus = Focus("notes.exe", editable=True, password=True)
    assert (rig.do("write", 1, "1234", False).code, rig.keyboard.sent) == ("password_field", [])


@pytest.mark.parametrize("n,text,code", [(1, "ก" * 1001, "too_long"), (1, " \n ", "empty"), (2, "x", "not_a_field"),
                                         (40, "x", "bad_number"), (None, "x", "not_a_field")])
def test_what_cannot_be_written(n, text, code):
    rig = started(box("Search"), button("Next"), app="notes")
    assert rig.do("check_write", n, text, False).code == code
    assert rig.do("write", n, text, False).code == code and rig.keyboard.sent == []


def test_writing_where_it_pointed():
    rig = picture_only()
    rig.task.allow_points(rig.id)
    rig.do("point", 10, 20, "Name")
    rig.desktop._focus = None  # such an app does not tell
    assert rig.do("write", None, "hello", False).ok and rig.keyboard.sent == ["hello"]
    assert rig.do("check_write", None, "hello", True).code == "ask"
    rig.desktop._focus = Focus("notes.exe", editable=True, password=True)
    assert rig.do("write", None, "hello", False).code == "password_field"


# stopping and ending


@pytest.mark.parametrize("hints", [True, False])
def test_stop_before_the_next_action(hints):
    rig = started(button("Next"), box("ค้นหา"), hints=hints)
    rig.task.stop.set()
    calls = [("check_press", 1), ("press", 1), ("check_point", 1, 1, "x"), ("point", 1, 1, "x"),
             ("check_write", 2, "x", False), ("write", 2, "x", False), ("scroll", True)]
    assert {rig.do(*c).code for c in calls} == {"stopped"}
    assert rig.task.look(rig.id).code == rig.task.alive(rig.id).code == "stopped"
    assert rig.screen.pressed == rig.screen.clicked == rig.screen.values == rig.keyboard.sent == []


def test_stop_while_the_cursor_glides():
    rig = started(button("Next"))
    rig.task._sleep = lambda s: rig.task.stop.set()
    assert (rig.do("press", 1).code, rig.screen.pressed) == ("stopped", [])


def test_opening_another_app_does_not_clear_the_stop():
    rig = started(button("Next"))
    rig.task.stop.set()
    rig.actions.open_app("spotify")
    assert rig.do("press", 1).code == "stopped"


def test_a_silent_agent_ends_the_task():
    rig = started()
    rig.clock.now += 9
    assert rig.task.alive(rig.id).ok
    rig.clock.now += 9
    rig.task.sweep()
    assert rig.task.alive(rig.id).ok
    rig.clock.now += 10.1
    rig.task.sweep()
    assert rig.task.alive(rig.id).code == "no_task" and rig.cursor.shown[-1] == ("done", "หยุดแล้ว")
    assert rig.do("press", 1).code == "no_task"
    assert rig.start().ok


def test_ending_stops_what_still_runs_and_a_stop_while_opening_leaves_nothing_behind():
    rig = started()
    rig.task.end(rig.id, "stopped")
    assert rig.task.stop.is_set()
    rig.screen.home = lambda hwnd: rig.task.stop.set() or ""
    rig.screen.shows.append(Item("link", "x", value="https://a"))
    assert rig.start().code == "stopped"
    rig.screen.home = lambda hwnd: ""
    assert rig.start().ok


@pytest.mark.parametrize("outcome,label", [("done", "เสร็จแล้ว"), ("failed", "ทำไม่สำเร็จ"), ("stopped", "หยุดแล้ว")])
def test_the_end_is_shown(outcome, label):
    rig = started()
    assert rig.task.end(rig.id, outcome).ok and rig.cursor.shown[-1] == ("done", label)
    assert rig.task.end(rig.id, outcome).code == "no_task"


def test_private_text_is_not_logged(caplog):
    row = Item("item", "ห้องลับ, พรุ่งนี้เจอกันนะ", rect=AT)
    rig = started(box("ค้นหา"), row, button("Next"))
    with caplog.at_level(logging.DEBUG):
        rig.do("write", 1, "ความลับ", False)
        rig.do("press", 2)
        rig.do("press", 3)
    assert "ความลับ" not in caplog.text and "เจอกัน" not in caplog.text
    assert "7 characters" in caplog.text and "Next" in caplog.text


def landing(rig, *, enter=False, text="เพลง"):
    """How long the app stays in front after the last key, and what its field held by then."""
    sent, gave_back = [], []
    send, borrow = rig.keyboard.send, rig.quiet.borrow

    holds, rig.screen.holds = rig.screen.holds, None

    def noted(text):
        sent.append(rig.clock())
        rig.screen.holds = holds
        return send(text)

    @contextmanager
    def watched(hwnd):
        with borrow(hwnd) as came:
            yield came
            gave_back.append((rig.clock(), rig.screen.takes_reads))
    rig.keyboard.send, rig.quiet.borrow = noted, watched
    rig.do("write", 1, text, enter)
    (at, reads), = gave_back
    return at - sent[-1], reads


def test_the_front_is_given_back_once_the_letters_are_in():
    rig = started(box("ค้นหา"), covered=True)
    rig.screen.holds, rig.screen.takes_reads = "เพลง", 3
    waited, reads = landing(rig)
    assert reads < 0 and 0 < waited <= 1.0


def test_an_app_that_does_not_tell_gets_a_moment():
    rig = started(box("ค้นหา"), covered=True)
    waited, _ = landing(rig)
    assert 0.2 <= waited <= 0.5


def test_enter_gets_a_moment_too():
    rig = started(box("ค้นหา"), covered=True)
    rig.screen.holds = "เพลง"
    waited, _ = landing(rig, enter=True)
    assert waited >= 0.2


def test_a_field_that_changes_the_text_is_not_waited_for_long():
    rig = started(box("ค้นหา"), covered=True)
    rig.screen.holds = "PLENG"
    waited, _ = landing(rig)
    assert waited <= 1.3


# what changed since the list was read


@pytest.mark.parametrize("hints,covered", [(True, False), (True, True), (False, False)])
def test_a_draft_you_wrote_since_the_list_was_read_is_left_alone(hints, covered):
    rig = started(box("ข้อความ"), app="line", hints=hints, covered=covered)
    rig.screen.holds = "ของผม"
    rig.screen.shows[0] = box("ข้อความ", value="ของผม")
    r = rig.do("write", 1, "ดีจ้า", False)
    assert (r.code, rig.screen.values, rig.keyboard.sent) == ("stale", [], []) and "ของผม" in r.data["list"]
    assert rig.do("write", 1, "ดีจ้า", False).code == "has_draft"


def test_a_yes_to_enter_does_not_cover_text_that_came_later():
    rig = started(box("Rename", value="old"), app="notes")
    rig.screen.holds = "something else"
    assert (rig.do("write", 1, "", True).code, rig.screen.entered) == ("stale", 0)


@pytest.mark.parametrize("now", ["", "ข้อความ", "\n"])
def test_a_placeholder_that_comes_and_goes_is_no_change(now):
    rig = started(box("ข้อความ", value="ข้อความ"), app="line")
    rig.screen.holds = now
    assert rig.do("write", 1, "ดีจ้า", False).ok


@pytest.mark.parametrize("by_point", [True, False])
@pytest.mark.parametrize("field,enter,code", [
    (box("ข้อความ", value="ของผม"), False, "has_draft"), (box("Message"), True, "never"),
    (box("Terminal 1, bash"), False, "never"), (box("PIN", password=True), False, "password_field")])
def test_writing_where_it_pointed_follows_the_rules_of_a_listed_field(by_point, field, enter, code):
    rig = started(field, app="notes", away=False)
    rig.task.allow_points(rig.id)
    if by_point:
        assert rig.do("point", 150, 120, "box").ok
    else:  # the text cursor is there for another reason
        assert rig.do("point", 500, 500, "box").ok
        rig.desktop._focus = Focus("notes.exe", editable=True, password=False, rect=AT)
    assert rig.do("check_write", None, "x", enter).code == code
    assert (rig.do("write", None, "x", enter).code, rig.keyboard.sent, rig.screen.entered) == (code, [], 0)


@pytest.mark.parametrize("name,enter", [("Terminal 1, bash", False), ("Message #general", True)])
def test_a_field_only_the_text_cursor_knows_follows_the_rules_too(name, enter):
    rig = picture_only()
    rig.task.allow_points(rig.id)
    rig.do("point", 10, 20, "Name")
    rig.desktop._focus = Focus("notes.exe", editable=True, password=False, name=name)
    assert (rig.do("write", None, "x", enter).code, rig.keyboard.sent, rig.screen.entered) == ("never", [], 0)


def test_a_dialog_that_opened_since_makes_the_list_old():
    rig = started(button("Next"), box("ค้นหา"))
    rig.desktop.open["Spotify.exe"].insert(0, 8)
    assert (rig.do("press", 1).code, rig.screen.pressed) == ("stale", [])
    assert rig.do("press", 1).ok


@pytest.mark.parametrize("call,args", [("press", (1,)), ("write", (1, "เพลง", False))])
def test_a_field_is_clicked_where_it_is_now(call, args):
    rig = started(box("ค้นหา"))
    rig.screen.moved["ค้นหา"] = (500, 300, 600, 340)
    assert rig.do(call, *args).ok
    assert rig.screen.clicked == [(550, 320)]


def test_the_text_cursor_is_looked_for_where_the_field_is_now():
    rig = started(box("ค้นหา"), app="notes")
    rig.screen.moved["ค้นหา"] = (500, 300, 600, 340)
    rig.desktop._focus = Focus("notes.exe", editable=True, password=False, rect=(500, 300, 600, 340))
    assert rig.do("write", 1, "x", False).ok and rig.keyboard.sent == ["x"]


# waiting without keeping others waiting


def test_a_covered_picture_app_answers_at_once_that_it_waits():
    rig = picture_only()
    rig.task.allow_points(rig.id)
    rig.look_away()
    began = rig.clock.now
    r = rig.task.point(rig.id, rig.seen, 10, 20, "OK")
    assert (r.code, r.data["wait"], rig.clock.now) == ("app_behind", True, began)


def test_a_stop_while_typing_waits_for_the_letters_that_were_sent():
    rig = started(box("ค้นหา"), covered=True)
    rig.keyboard.on_send = rig.task.stop.set
    waited, _ = landing(rig, text="ก" * 50)
    assert waited >= 0.2 and len(rig.keyboard.sent) == 1

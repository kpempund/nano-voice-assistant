import json

import pytest

from pc_control.allowed import Allowed, never
from pc_control.apps import App, Start
from pc_control.installed import Installed
from tests.fakes import APPS, FakeDesktop, FakeKeyboard, actions, ready

NOTEPAD = Installed("Notepad", "MS.Notepad!App", exe=r"C:\Apps\notepad.exe")


def app(name, exe="", **more):
    return App(id=name, name=name, exe=exe, start=Start(shell=name), **more)


def test_first_use_needs_an_ok_and_is_remembered(tmp_path):
    path = tmp_path / "pc-apps.json"
    allowed, notes = Allowed(path), app("Notes")
    assert not allowed.may(notes, "open") and not allowed.may(notes, "task")
    allowed.allow(notes, "task")
    again = Allowed(path)
    assert again.may(notes, "open") and again.may(notes, "task")


def test_open_does_not_allow_tasks(tmp_path):
    allowed, notes = Allowed(tmp_path / "a.json"), app("Notes")
    allowed.allow(notes, "open")
    assert allowed.may(notes, "open") and not allowed.may(notes, "task")
    allowed.allow(notes, "task")
    allowed.allow(notes, "open")
    assert allowed.may(notes, "task")  # allowing less later takes nothing away


def test_phase_one_apps_need_no_question(tmp_path):
    allowed = Allowed(tmp_path / "a.json")
    assert all(allowed.may(a, "open") for a in APPS.values())
    assert {a.id for a in APPS.values() if allowed.may(a, "task")} == {"spotify", "discord", "line"}


@pytest.mark.parametrize("it", [
    app("Terminal", aumid="Microsoft.WindowsTerminal_8wekyb3d8bbwe!App"), app("Command Prompt", r"C:\Windows\System32\cmd.exe"),
    app("Windows PowerShell"), app("PowerShell 7 (x64)", r"C:\Program Files\PowerShell\7\pwsh.exe"), app("Git Bash"),
    app("Ubuntu 24.04"), app("KeePassXC"), app("Bitwarden"), app("1Password"), app("Registry Editor", r"C:\Windows\regedit.exe"),
    app("Warp"), app("Notes", r"C:\Programs\Warp\warp.exe"), app("ConEmu (x64)"), app("Notes", r"C:\ConEmu\ConEmu64.exe"),
    app("Cmder"), app("MobaXterm"), app("Rio", r"C:\rio\rio.exe"), app("Run"), app("Kitty", r"C:\k\kitty.exe"),
    app("MySQL 8.0 Command Line Client", r"C:\MySQL\bin\mysql.exe"), app("My notes", r"C:\Windows\System32\cmd.exe"),
])
def test_never_apps_cannot_be_allowed(it, tmp_path):
    allowed = Allowed(tmp_path / "a.json")
    assert never(it)
    with pytest.raises(PermissionError):
        allowed.allow(it, "open")
    assert not allowed.may(it, "open")


@pytest.mark.parametrize("name", ["Notepad", "Calculator", "Word", "Docker Desktop", "File Explorer", "Password Quiz", "Run Tracker", "Temple Run 2"])
def test_ordinary_apps_are_not_refused(name):
    assert not never(app(name))


def test_the_window_counts_not_only_the_name():
    assert never(app("Notes"), r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")


@pytest.mark.parametrize("text", ["{ not json", '{"v": 1, "apps": 5}', "[]"])
def test_a_damaged_file_starts_empty(tmp_path, text):
    path = tmp_path / "a.json"
    path.write_text(text, encoding="utf-8")
    allowed = Allowed(path)
    assert not allowed.may(app("Notes"), "open")
    assert (tmp_path / "a.json.bad").read_text("utf-8") == text
    allowed.allow(app("Notes"), "open")
    assert json.loads(path.read_text("utf-8"))["apps"] == {"Notes": ["open"]}


def test_a_new_app_is_not_opened_before_you_allow_it():
    d = FakeDesktop(windows={"notepad.exe": [7]})
    a = actions(desktop=d, installed_apps=[NOTEPAD])
    r = a.open_app("notepad")
    assert (r.code, r.data) == ("needs_ok", {"app": "Notepad", "id": NOTEPAD.aumid})
    assert d.calls == []
    assert a.allow_app(NOTEPAD.aumid, "open").ok
    assert a.open_app("notepad").ok and d.fronted == [7]


def test_typing_in_a_new_app_needs_the_same_ok():
    a = actions(desktop=ready("notepad.exe"), keyboard=FakeKeyboard(), installed_apps=[NOTEPAD])
    assert a.type_text("notepad", "x").code == "needs_ok"


def test_find_app_answers_without_touching_anything():
    a = actions(desktop=FakeDesktop(), installed_apps=[NOTEPAD, Installed("Git Bash", "g", exe=r"C:\Git\git-bash.exe")])
    assert a.find_app("notepad", "task").code == "needs_ok"
    assert a.find_app("spotify", "task").data == {"app": "Spotify", "id": "spotify"}
    assert a.find_app("git bash", "open").code == "never_app"
    unknown = a.find_app("notepat", "open")
    assert unknown.code == "unknown_app" and unknown.data == {"close": ["Notepad"]}


def test_allowing_something_else_is_refused():
    a = actions(desktop=FakeDesktop(), installed_apps=[Installed("Git Bash", "g", exe=r"C:\Git\git-bash.exe")])
    assert a.allow_app("g", "open").code == "never_app"
    assert a.allow_app("nothing", "open").code == "unknown_app"
    assert a.allow_app("spotify", "everything").code == "bad_command"


def test_a_window_of_a_never_program_is_not_brought_forward():
    d = FakeDesktop(windows={"Spotify.exe": [7]})
    d.program = lambda hwnd: r"C:\Windows\System32\cmd.exe"
    assert actions(desktop=d).open_app("spotify").code == "never_app"
    assert d.fronted == []

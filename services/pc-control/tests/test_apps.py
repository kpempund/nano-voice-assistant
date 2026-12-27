from pathlib import Path

import pytest

from pc_control.apps import find_app, load_apps

APPS = load_apps(Path(__file__).resolve().parents[1] / "apps.yaml")


@pytest.mark.parametrize("heard,app_id", [
    ("spotify", "spotify"), ("Spotify", "spotify"), ("สปอติฟาย", "spotify"),
    ("สปอตติฟายด์", "spotify"), ("วีเอส โค้ด", "vscode"), ("VS Code", "vscode"), ("vs-code", "vscode"),
    ("ไลน์", "line"), ("โครม", "chrome"),
    ("Google Chrome", "chrome"), ("Microsoft Edge", "edge"), ("Visual Studio Code", "vscode"),
])
def test_finds_the_app_from_what_was_heard(heard, app_id):
    assert find_app(APPS, heard).id == app_id


@pytest.mark.parametrize("heard", ["", "  ", "โน้ตแพด", "powershell", "โค้ด", "ไลฟ์"])
def test_anything_else_is_unknown(heard):
    assert find_app(APPS, heard) is None


def test_typing_is_off_for_browsers_and_docker():
    assert {a.id for a in APPS.values() if not a.can_type} == {"docker", "chrome", "edge"}


def write(tmp_path, text):
    p = tmp_path / "apps.yaml"
    p.write_text(text, encoding="utf-8")
    return p


ONE = "  {id}:\n    name: {id}\n    thai: [{thai}]\n    process: {id}.exe\n    start: {{exe: 'c:/{id}.exe'}}\n    type: false\n"


def test_a_missing_name_names_the_app_and_the_field(tmp_path):
    with pytest.raises(ValueError, match="notes.*name"):
        load_apps(write(tmp_path, "apps:\n  notes:\n    process: n.exe\n"))


def test_only_hints_are_marked():
    assert {a.id for a in APPS.values() if a.quiet} == {"spotify", "line"}
    assert {a.id for a in APPS.values() if a.chat} == {"discord", "line"}


def test_a_spelling_used_twice_is_an_error(tmp_path):
    text = "apps:\n" + ONE.format(id="a", thai="โน้ต") + ONE.format(id="b", thai="โน้ต")
    with pytest.raises(ValueError, match="โน้ต"):
        load_apps(write(tmp_path, text))

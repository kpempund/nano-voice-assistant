from pathlib import Path

import pytest

from pc_control.apps import Start, load_apps
from pc_control.installed import Catalog, Installed, InstalledApps, keep, owns, program_of
from tests.fakes import installed

KNOWN = load_apps(Path(__file__).resolve().parents[1] / "apps.yaml")
LOCAL = r"C:\Users\me\AppData\Local"
SPOTIFY = Installed("Spotify", "SpotifyAB.X!Spotify", folder=r"C:\Program Files\WindowsApps\Spotify_1")
LINE = Installed("LINE", "NAVER.LINE!LINE", exe=LOCAL + r"\LINE\bin\LineLauncher.exe")
NOTEPAD = Installed("Notepad", "Microsoft.Notepad!App", folder=r"C:\Program Files\WindowsApps\Notepad_11")
MYSQL = Installed("MySQL 8.0 Command Line Client", "a", exe=r"C:\MySQL\bin\mysql.exe")
MYSQL_U = Installed("MySQL 8.0 Command Line Client - Unicode", "b", exe=r"C:\MySQL\bin\mysql.exe")
WORD = Installed("Word", "w", exe=r"C:\Office16\WINWORD.EXE")
EXCEL = Installed("Excel", "x", exe=r"C:\Office16\EXCEL.EXE")
CHARMAP = Installed("Character Map", "c", exe=r"C:\Windows\System32\charmap.exe")
ALL = [SPOTIFY, LINE, NOTEPAD, MYSQL, MYSQL_U, WORD, EXCEL, CHARMAP]


def catalog(apps=ALL, known=KNOWN):
    return Catalog(known, installed(apps))


def test_known_spelling_wins():
    app = catalog().find("สปอติฟาย")
    assert (app.id, app.name) == ("spotify", "Spotify")
    assert app.start == Start(aumid=SPOTIFY.aumid, args="--force-renderer-accessibility")


@pytest.mark.parametrize("heard,name", [("notepad", "Notepad"), ("Note pad", "Notepad"), ("excel", "Excel")])
def test_an_app_outside_the_file_is_found(heard, name):
    app = catalog().find(heard)
    assert app.name == name and app.id == app.start.shell


def test_part_of_a_name_is_enough_when_only_one_fits():
    assert catalog([Installed("Adobe Photoshop 2026", "ps", exe=r"C:\A\Photoshop.exe")]).find("photoshop").name == "Adobe Photoshop 2026"


def test_two_equal_names_are_not_guessed():
    c = catalog()
    assert c.find("mysql command line client") is None
    assert {MYSQL.name, MYSQL_U.name} <= set(c.close("mysql command line client"))


def test_an_unknown_name_offers_close_ones():
    c = catalog()
    assert c.find("exol") is None
    assert "Excel" in c.close("exol") and len(c.close("exol")) <= 5
    assert c.find("") is None and c.close("") == []


@pytest.mark.parametrize("name,target,folder,kept", [
    ("Word", r"C:\Office16\WINWORD.EXE", "", True), ("Calculator", "", r"C:\WindowsApps\Calc", True),
    ("Docs", "https://example.com", "", False), ("Manual", r"C:\x\manual.pdf", "", False),
    ("Uninstall LINE", r"C:\x\LineUnInst.exe", "", False), ("LINE Uninstall", r"C:\x\LineUnInst.exe", "", False),
    ("Control Panel", "", "", False),
])
def test_links_and_uninstallers_are_left_out(name, target, folder, kept):
    assert keep(name, target, folder) is kept


def test_file_explorer_counts_as_a_program():
    assert program_of("Microsoft.Windows.Explorer", "::{52205FD8}").lower().endswith("\\explorer.exe")
    assert program_of("w", WORD.exe) == WORD.exe


def test_everything_works_with_an_empty_file(tmp_path):
    p = tmp_path / "apps.yaml"
    p.write_text("apps: {}\n", encoding="utf-8")
    app = catalog(known=load_apps(p)).find("spotify")
    assert app.name == "Spotify" and app.start == Start(shell=SPOTIFY.aumid)


def test_a_known_app_that_is_not_in_the_list_keeps_its_own_start():
    assert catalog([]).find("cursor").start.exe.endswith("Cursor.exe")


def test_a_new_app_is_noticed():
    apps = []
    source = installed(apps)
    c = Catalog(KNOWN, source)
    assert c.find("excel") is None
    apps.append(EXCEL)
    source.clock.now += 60
    assert c.find("excel").name == "Excel"


def test_the_list_is_not_read_again_for_every_miss():
    reads = []
    source = InstalledApps(read=lambda: reads.append(1) or [], clock=lambda: 0.0)
    for _ in range(3):
        Catalog(KNOWN, source).find("nothing like this")
    assert len(reads) == 1


def test_line_window_is_found_from_its_launcher():
    line = catalog().find("line")
    assert owns(line, LOCAL + r"\LINE\bin\current\LINE.exe", "")
    assert not owns(line, LOCAL + r"\LINEARTS\x.exe", "")


def test_a_store_app_is_found_by_folder_or_by_the_windows_id():
    notepad = catalog().find("notepad")
    assert owns(notepad, NOTEPAD.folder + r"\Notepad\Notepad.exe", "")
    assert owns(notepad, r"C:\Windows\System32\ApplicationFrameHost.exe", NOTEPAD.aumid)
    assert not owns(notepad, r"C:\Windows\System32\ApplicationFrameHost.exe", "Other!App")


def test_two_programs_in_system32_are_not_mixed_up():
    charmap = catalog().find("character map")
    assert owns(charmap, r"c:\windows\system32\CHARMAP.EXE", "")
    assert not owns(charmap, r"C:\Windows\System32\cmd.exe", "")


def test_two_apps_in_one_folder_are_not_mixed_up():
    word = catalog().find("word")
    assert owns(word, WORD.exe, "") and not owns(word, EXCEL.exe, "")


VSCODE = Installed("Visual Studio Code", "vsc", exe=LOCAL + r"\Programs\Microsoft VS Code\Code.exe")
STUDIO = Installed("Visual Studio 2022", "vs", exe=r"C:\VS\devenv.exe")
EDGE = Installed("Microsoft Edge", "edge", exe=r"C:\Edge\msedge.exe")
EDGE_DEV = Installed("Microsoft Edge Dev", "edgedev", exe=r"C:\EdgeDev\msedge.exe")


def test_an_installed_app_is_better_than_a_loose_spelling():
    c = catalog([VSCODE, STUDIO, EDGE, EDGE_DEV])
    assert c.find("Microsoft Edge Dev").name == "Microsoft Edge Dev"
    assert c.find("Microsoft Edge").id == "edge"
    assert c.find("Visual Studio 2022").name == "Visual Studio 2022"
    assert c.find("Visual Studio") is None  # two fit: ask
    assert c.find("Microsoft Edg").id == "edge"  # nothing else fits: a loose spelling is fine


def test_a_known_app_found_by_part_of_its_name_keeps_its_hints():
    assert catalog([VSCODE]).find("Studio Code").id == "vscode"

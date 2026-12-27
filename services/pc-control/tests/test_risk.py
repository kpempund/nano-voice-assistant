from pathlib import Path

import pytest

from pc_control.apps import App, load_apps
from pc_control.risk import in_terminal, judge, judge_enter, place
from pc_control.screen import Item

APPS = load_apps(Path(__file__).parents[1] / "apps.yaml")
HOMES = {"spotify": "xpui.app.spotify.com", "discord": "discord.com", "line": ""}
UNKNOWN = App("someapp", "Some App")


@pytest.mark.parametrize("app,kind,name,value,want", [
    ("line", "button", "ส่ง", "", "never"), ("discord", "button", "Send a Gift", "", "never"),
    ("discord", "button", "Send Message", "", "never"), ("spotify", "button", "ส่งต่อเพลง", "", "ask"),
    ("spotify", "menu", "Delete", "", "ask"), ("spotify", "menu", "ลบเพลย์ลิสต์", "", "ask"),
    ("spotify", "button", "", "", "ask"), ("line", "button", "", "", "ask"),
    ("spotify", "button", "Play Call Me Maybe by Carly Rae Jepsen", "", "ok"),
    ("spotify", "link", "Post Malone", "https://xpui.app.spotify.com/artist/1", "ok"),
    ("spotify", "button", "Playlist actions", "", "ok"),
    ("discord", "link", "Free Nitro", "https://example.com/x", "ask"),
    ("discord", "link", "general", "https://discord.com/channels/1/2", "ok"),
    ("discord", "button", "Start Voice Call", "", "ask"), ("discord", "button", "Start Video Call", "", "ask"),
    ("line", "button", "กลุ่มเพื่อนสมัยเรียน, 12 people, เดี๋ยวโทร หานะ แล้วค่อย ลบ รูปทีหลัง", "", "ok"),
    ("spotify", "button", "Log out", "", "ask"), ("spotify", "button", "Blog", "", "ok"),
    ("spotify", "button", "DELETE this playlist and everything that you have put in it", "", "ask"),
])
def test_judge(app, kind, name, value, want):
    assert judge(Item(kind, name, value), place(APPS[app], [], HOMES[app])) == want


def test_an_app_nobody_marked_is_a_chat_when_it_has_a_message_box():
    send = Item("button", "Send")
    assert judge(send, place(UNKNOWN, [send], "")) == "ask"
    for box in ("Message #general", "Type a message...", "พิมพ์ข้อความ", "ตอบกลับ"):
        assert judge(send, place(UNKNOWN, [send, Item("field", box)], "")) == "never"
    assert judge(send, place(UNKNOWN, [Item("field", "Subject"), Item("text", "Message")], "")) == "ask"


def test_enter():
    where = place(UNKNOWN, [], "")
    for name, want in {
        "What do you want to play?": "ok", "ค้นหา": "ok", "Search messages": "ok", "Rename": "ask", "": "ask",
        "Message @x": "never", "ข้อความ": "never", "Terminal 1, bash": "never",
    }.items():
        assert judge_enter(Item("field", name), where) == want, name


def test_a_terminal_panel():
    assert in_terminal(Item("field", "Terminal 1, bash"))
    assert not in_terminal(Item("button", "Terminal 1")) and not in_terminal(Item("field", "Name"))

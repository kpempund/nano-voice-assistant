"""Which buttons may be pressed, which ask you first, and which are never pressed."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from pc_control.apps import App
from pc_control.screen import Item

Verdict = Literal["ok", "ask", "never"]

_MESSAGE_BOX = ("message", "enter a message", "type a message", "write a message", "reply", "chat", "comment",
                "ข้อความ", "พิมพ์ข้อความ", "ส่งข้อความ", "ตอบกลับ", "แสดงความคิดเห็น")
_SEARCH = ("search", "find", "what do you want", "ค้นหา")
_PLAYS = ("play", "pause", "เล่น", "หยุดชั่วคราว")
_ENGLISH = ("delete|remove|clear|leave|block|report|buy|pay|purchase|subscribe|upgrade|post|publish|share|invite|call|"
            "log out|sign out|uninstall")
_THAI = "ลบ|ล้าง|ออกจาก|บล็อก|รายงาน|ซื้อ|จ่าย|ชำระ|สมัคร|โพสต์|เผยแพร่|แชร์|เชิญ|โทร|ถอนการติดตั้ง"
_SEND = re.compile(r"\bsend\b|^ส่ง", re.I)
_RISKY = re.compile(rf"\b(?:{_ENGLISH})\b|(?:^|(?<=\s))(?:{_THAI})", re.I)
_RISKY_IN_CHAT = re.compile(r"\bvideo\b|วิดีโอคอล", re.I)
SHORT_NAME = 40  # a longer one is a row named with its content, where any word can turn up


@dataclass(frozen=True)
class Place:
    chat: bool
    home: str = ""


def is_message_box(item: Item) -> bool:
    return item.kind == "field" and item.name.strip().lower().startswith(_MESSAGE_BOX)


def is_search(item: Item) -> bool:
    return item.kind == "field" and any(word in item.name.lower() for word in _SEARCH)


def in_terminal(item: Item) -> bool:
    return item.kind == "field" and item.name.strip().lower().startswith("terminal")


def place(app: App, items: list[Item], home: str) -> Place:
    return Place(app.chat or any(map(is_message_box, items)), home)


def judge(item: Item, where: Place) -> Verdict:
    name = item.name.strip()
    if item.kind not in ("text", "item", "link") and _SEND.search(name):
        return "never" if where.chat else "ask"
    if not name:
        return "ask"
    if item.kind in ("link", "item"):
        return "ask" if item.kind == "link" and _leaves(item.value, where.home) else "ok"
    if name.lower().startswith(_PLAYS):
        return "ok"
    for risky in (_RISKY, _RISKY_IN_CHAT) if where.chat else (_RISKY,):
        found = risky.search(name)
        if found and (len(name) <= SHORT_NAME or found.start() == 0):
            return "ask"
    return "ok"


def judge_enter(field: Item, where: Place) -> Verdict:
    if is_message_box(field) or in_terminal(field):
        return "never"
    return "ok" if is_search(field) else "ask"


def _leaves(address: str, home: str) -> bool:
    try:
        host = urlsplit(address).hostname or ""
    except ValueError:
        return True
    return bool(home and host and host != home)

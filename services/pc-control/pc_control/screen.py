"""What a window shows, as a numbered list, and acting on one thing in it.

Asks Windows UI Automation for everything in one query: one question per item would take seconds."""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import POINTER, wintypes
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

import comtypes
import comtypes.client

from pc_control.desktop import user32
from pc_control.keyboard import Keyboard

comtypes.client.GetModule("UIAutomationCore.dll")
from comtypes.gen import UIAutomationClient as U  # noqa: E402  (made by the line above)

Kind = Literal["button", "menu", "tab", "checkbox", "radio", "link", "item", "field", "text"]

_KINDS: dict[int, Kind] = {
    50000: "button", 50002: "checkbox", 50003: "field", 50004: "field", 50005: "link", 50007: "item",
    50011: "menu", 50013: "radio", 50019: "tab", 50020: "text", 50024: "item", 50029: "item",
    50030: "field",  # a document: Notepad's page is one, and so is a web page, which is read-only
}
_DOCUMENT = 50030
_TYPE, _NAME, _RECT, _ENABLED, _PASSWORD, _OFFSCREEN = 30003, 30005, 30001, 30010, 30019, 30022
_CAN_INVOKE, _CAN_SELECT, _HAS_VALUE = 30031, 30036, 30043
_VALUE, _READ_ONLY, _SCROLLS_DOWN, _EXPANDED, _SELECTED, _TOGGLED = 30045, 30046, 30058, 30070, 30079, 30086
_CACHED = (_TYPE, _NAME, _RECT, _ENABLED, _PASSWORD, _CAN_INVOKE, _CAN_SELECT, _HAS_VALUE, _VALUE, _READ_ONLY,
           _EXPANDED, _SELECTED, _TOGGLED)
_NO_AMOUNT, _PAGE_UP, _PAGE_DOWN = 2, 0, 3

SMALLEST = 3  # px
READS, READ_AGAIN_S = 4, 0.25
MAX_CHARS, MAX_NAME, MAX_VALUE, MAX_TEXT = 14_000, 90, 60, 80
MORE = "(more below: scroll)"

WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEWHEEL = 0x200, 0x201, 0x202, 0x20A
MK_LBUTTON = 1
WHEEL_TURN = 3 * 120
CWP_SKIP_HIDDEN_DISABLED_TRANSPARENT = 0x7
BROWSER_PAGE = "Chrome_RenderWidgetHostHWND"

_ChildProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumChildWindows.argtypes = [wintypes.HWND, _ChildProc, wintypes.LPARAM]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.ScreenToClient.argtypes = [wintypes.HWND, POINTER(wintypes.POINT)]
user32.ChildWindowFromPointEx.argtypes = [wintypes.HWND, wintypes.POINT, wintypes.UINT]
user32.ChildWindowFromPointEx.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


@dataclass(frozen=True)
class Item:
    kind: Kind
    name: str  # "" when it has none
    value: str = ""  # a field's text, a link's address
    state: str = ""  # "on", "off", "selected", "open", "closed", "disabled"
    password: bool = False
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    ref: object = field(default=None, compare=False)


def _line(text: str, limit: int) -> str:
    return " ".join(text.split()).replace('"', "'")[:limit]


def render(items: list[Item]) -> str:
    lines: list[str] = []
    names = "\n".join(i.name for i in items if i.kind != "text")
    size = 0
    for n, item in enumerate(items, 1):
        if item.kind == "text":
            if not item.name or item.name in names:
                continue
            line = f'  "{_line(item.name, MAX_TEXT)}"'
        else:
            line = f'[{n}] {item.kind} ' + (f'"{_line(item.name, MAX_NAME)}"' if item.name else "(no name)")
            if item.password:
                line += " (password)"
            elif item.kind == "field":
                line += f' value="{_line(item.value, MAX_VALUE)}"'
            if item.state:
                line += f" ({item.state})"
        if size + len(line) + 1 > MAX_CHARS - len(MORE):
            return "\n".join([*lines, MORE])
        size += len(line) + 1
        lines.append(line)
    return "\n".join(lines)


class Screen:
    def __init__(self) -> None:
        self._mine = threading.local()

    @property
    def _uia(self):
        if not hasattr(self._mine, "uia"):
            self._mine.uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        return self._mine.uia

    def items(self, hwnd: int) -> list[Item]:
        """What is on screen inside the window, in reading order."""
        for _ in range(READS - 1):
            try:
                return self._read(hwnd)
            except comtypes.COMError:  # something vanished while we read
                time.sleep(READ_AGAIN_S)
        return self._read(hwnd)

    def _read(self, hwnd: int) -> list[Item]:
        uia = self._uia
        wanted = None
        for kind in _KINDS:
            one = uia.CreatePropertyCondition(_TYPE, kind)
            wanted = one if wanted is None else uia.CreateOrCondition(wanted, one)
        wanted = uia.CreateAndCondition(wanted, uia.CreatePropertyCondition(_OFFSCREEN, False))
        cache = uia.CreateCacheRequest()
        for prop in _CACHED:
            cache.AddProperty(prop)
        found = uia.ElementFromHandle(hwnd).FindAllBuildCache(U.TreeScope_Descendants, wanted, cache)
        window = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(window))
        items = (_item(found.GetElement(i), window) for i in range(found.Length))
        return [i for i in items if i]

    def home(self, hwnd: int) -> str:
        """The host of the page a web-based app shows, "" when there is none."""
        try:
            uia = self._uia
            cache = uia.CreateCacheRequest()
            cache.AddProperty(_VALUE)
            pages = uia.ElementFromHandle(hwnd).FindAllBuildCache(
                U.TreeScope_Descendants, uia.CreatePropertyCondition(_TYPE, _DOCUMENT), cache)
            for i in range(pages.Length):
                address = str(pages.GetElement(i).GetCachedPropertyValue(_VALUE) or "")[:2000]
                if address.startswith(("http://", "https://")):
                    return urlsplit(address).hostname or ""
        except (comtypes.COMError, ValueError):
            pass
        return ""

    def same(self, item: Item) -> bool:
        """Still there, with the same name and kind."""
        try:
            return ((item.ref.CurrentName or "").strip() == item.name
                    and _KINDS.get(item.ref.CurrentControlType) == item.kind)
        except comtypes.COMError:
            return False

    def rect(self, item: Item) -> tuple[int, int, int, int] | None:
        """Where it is now, or None when it does not tell."""
        try:
            r = item.ref.CurrentBoundingRectangle
        except comtypes.COMError:
            return None
        return (r.left, r.top, r.right, r.bottom) if r.right > r.left and r.bottom > r.top else None

    def press(self, item: Item) -> bool:
        try:
            if p := _pattern(item, 10000, U.IUIAutomationInvokePattern):
                p.Invoke()
            elif p := _pattern(item, 10010, U.IUIAutomationSelectionItemPattern):
                p.Select()
            elif p := _pattern(item, 10015, U.IUIAutomationTogglePattern):
                p.Toggle()
            elif p := _pattern(item, 10005, U.IUIAutomationExpandCollapsePattern):
                p.Collapse() if p.CurrentExpandCollapseState == 1 else p.Expand()
            elif p := _pattern(item, 10018, U.IUIAutomationLegacyIAccessiblePattern):
                p.DoDefaultAction()
            else:
                return False
            return True
        except comtypes.COMError:
            return False

    def click(self, hwnd: int, x: int, y: int) -> None:
        """A click at a point on the screen, handed to the window. Your mouse does not move."""
        target = _window_at(hwnd, x, y)
        point = wintypes.POINT(x, y)
        user32.ScreenToClient(target, ctypes.byref(point))
        for message, keys in ((WM_MOUSEMOVE, 0), (WM_LBUTTONDOWN, MK_LBUTTON), (WM_LBUTTONUP, 0)):
            user32.PostMessageW(target, message, keys, _pair(point.x, point.y))

    def enter(self) -> bool:
        return Keyboard().enter()

    def focus(self, item: Item) -> bool:
        try:
            item.ref.SetFocus()
            return True
        except comtypes.COMError:
            return False

    def set_value(self, item: Item, text: str) -> bool:
        try:
            p = _pattern(item, 10002, U.IUIAutomationValuePattern)
            if not p or p.CurrentIsReadOnly:
                return False
            p.SetValue(text)
            return True
        except comtypes.COMError:
            return False

    def value(self, item: Item) -> str | None:
        """What the field holds now, or None when it does not tell."""
        try:
            p = _pattern(item, 10002, U.IUIAutomationValuePattern)
            return p.CurrentValue or "" if p else None
        except comtypes.COMError:
            return None

    def scroll(self, hwnd: int, down: bool) -> bool:
        """One page, in the largest area that scrolls."""
        try:
            uia = self._uia
            can = uia.CreateAndCondition(uia.CreatePropertyCondition(_SCROLLS_DOWN, True),
                                         uia.CreatePropertyCondition(_OFFSCREEN, False))
            areas = uia.ElementFromHandle(hwnd).FindAll(U.TreeScope_Subtree, can)
            if areas.Length:
                area = max((areas.GetElement(i) for i in range(areas.Length)), key=_size)
                p = area.GetCurrentPattern(10004).QueryInterface(U.IUIAutomationScrollPattern)
                p.Scroll(_NO_AMOUNT, _PAGE_DOWN if down else _PAGE_UP)
                return True
        except (comtypes.COMError, ValueError):
            pass
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        turn = -WHEEL_TURN if down else WHEEL_TURN
        return bool(user32.PostMessageW(_window_at(hwnd, x, y), WM_MOUSEWHEEL, _pair(0, turn), _pair(x, y)))


def _item(e, window: wintypes.RECT) -> Item | None:
    get, r = e.GetCachedPropertyValue, e.CachedBoundingRectangle
    if r.right - r.left < SMALLEST or r.bottom - r.top < SMALLEST:
        return None
    # some apps report rows far outside the window as on screen
    x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    if not (window.left <= x <= window.right and window.top <= y <= window.bottom):
        return None
    kind = _KINDS[e.CachedControlType]
    if e.CachedControlType == _DOCUMENT and (not get(_HAS_VALUE) or get(_READ_ONLY)):
        return None
    if kind == "item" and not (get(_CAN_INVOKE) or get(_CAN_SELECT)):
        return None
    name = (e.CachedName or "").strip()
    if kind == "text" and not name:
        return None
    password = bool(e.CachedIsPassword)
    value = str(get(_VALUE) or "") if kind in ("field", "link") and not password else ""
    state = ""
    if not e.CachedIsEnabled:
        state = "disabled"
    elif get(_SELECTED):
        state = "selected"
    elif get(_TOGGLED) in (0, 1):
        state = "on" if get(_TOGGLED) else "off"
    elif get(_EXPANDED) in (0, 1):
        state = "open" if get(_EXPANDED) else "closed"
    return Item(kind, name, value, state, password, (r.left, r.top, r.right, r.bottom), e)


def _pattern(item: Item, pattern: int, interface):
    p = item.ref.GetCurrentPattern(pattern)
    return p.QueryInterface(interface) if p else None


def _size(e) -> int:
    r = e.CurrentBoundingRectangle
    return (r.right - r.left) * (r.bottom - r.top)


def _pair(low: int, high: int) -> int:
    return (high & 0xFFFF) << 16 | (low & 0xFFFF)


def _window_at(hwnd: int, x: int, y: int) -> int:
    """The part of the window that takes the mouse at a point: a browser page, else the innermost control."""
    pages: list[int] = []

    def visit(child, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(child, name, 64)
        r = wintypes.RECT()
        user32.GetWindowRect(child, ctypes.byref(r))
        if name.value == BROWSER_PAGE and user32.IsWindowVisible(child) and r.left <= x < r.right and r.top <= y < r.bottom:
            pages.append(child)
        return True

    user32.EnumChildWindows(hwnd, _ChildProc(visit), 0)
    if pages:
        return pages[0]
    while True:
        point = wintypes.POINT(x, y)
        user32.ScreenToClient(hwnd, ctypes.byref(point))
        child = user32.ChildWindowFromPointEx(hwnd, point, CWP_SKIP_HIDDEN_DISABLED_TRANSPARENT)
        if not child or child == hwnd:
            return hwnd
        hwnd = child

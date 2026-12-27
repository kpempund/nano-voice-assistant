"""One task inside one app: what may be done, when, and what the helper sees afterwards.

The helper sees a numbered list and a picture. Every number belongs to one reading (`seen`); anything that
changed since is refused, so a press never lands on something else."""

from __future__ import annotations

import base64
import logging
import secrets
import time
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import replace as changed
from typing import Literal

from pc_control import picture, risk
from pc_control.actions import Actions
from pc_control.allowed import never
from pc_control.apps import App
from pc_control.cursor import GLIDE_S, Cursor, NullCursor
from pc_control.picture import Picture
from pc_control.result import Result, refused
from pc_control.screen import Item, render
from pc_control.stop import StopFlag
from pc_control.typing import MAX_TEXT, Typer, clean_text

POLL_S = 0.2
READY_WAIT_S = 3.0
ENOUGH = 5  # things to press; an app that names fewer is worked by picture
STILL_WAIT_S = 1.5
BEHIND_WAIT_S = 60.0
IDLE_S, IDLE_WAIT_S = 0.8, 10.0
FIELD_WAIT_S = 1.5
LANDED_S, LANDED_WAIT_S = 0.3, 1.0
SILENT_S = 10.0
LOGGED_NAME = 40  # longer names are rows with someone's message in them
ENDS = {"done": "เสร็จแล้ว", "failed": "ทำไม่สำเร็จ", "stopped": "หยุดแล้ว"}
WAITING = "รอยืนยันที่หน้า Nano"

log = logging.getLogger("pc_control")


def _plain(text: str) -> str:
    """For comparing what a field holds: web fields add line ends and invisible marks."""
    return " ".join(text.replace("\ufeff", "").replace("\u200b", "").split())


def _middle(item: Item) -> tuple[int, int]:
    left, top, right, bottom = item.rect
    return (left + right) // 2, (top + bottom) // 2


class Task:
    def __init__(
        self,
        *,
        actions: Actions,
        desktop,
        screen,
        quiet,
        keyboard,
        cursor: Cursor | None = None,
        take: Callable[..., Picture | None] = picture.take,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.stop = StopFlag()  # its own: opening another app must not clear it
        self._actions = actions
        self._desktop = desktop
        self._screen = screen
        self._quiet = quiet
        self._cursor = cursor or NullCursor()
        self._take = take
        self._clock = clock
        self._sleep = sleep
        self._typer = Typer(desktop, keyboard, stop=self.stop, clock=clock, sleep=lambda s: self._sleep(s))
        self._id = ""
        self._last_call = 0.0

    # starting and ending

    def start(self, app: str) -> Result:
        if self._id:
            return refused("busy")
        self.stop.clear()
        known, problem = self._actions.look_up(app, "task")
        if problem:
            return problem
        opened = self._actions.open_app(app)
        if not opened.ok:
            return opened
        self._id, self._last_call = secrets.token_hex(4), self._clock()
        self._app: App = known
        self._hwnd = self._listed_hwnd = 0  # the window now, and the one the list was read from
        self._behind_since: float | None = None
        self._others: set[int] = set()  # its windows that were open before and are not part of this
        self._seen = 0
        self._items: list[Item] = []
        self._home = ""
        self._picture: Picture | None = None
        self._by_picture = self._points_allowed = self._pointed = False
        self._target: tuple[int, int] | None = None
        self._written: dict[str, str] = {}
        result = self._first_look()
        if self.stop.is_set():
            result = refused("stopped", app=known.name)
        if not result.ok:
            self._id = ""
            self._show("done")
        return result

    def _first_look(self) -> Result:
        deadline = self._clock() + READY_WAIT_S
        while True:
            windows = self._desktop.windows_of(self._app)
            if windows:  # a start screen may have made way for the real window
                self._hwnd, self._others = windows[0].hwnd, {w.hwnd for w in windows[1:]}
            if problem := self._window_problem(check=True):
                return problem
            self._read()
            enough = sum(i.kind != "text" for i in self._items) >= ENOUGH
            if enough or self._clock() >= deadline:
                break
            self._sleep(POLL_S)
            if self.stop.is_set():
                return refused("stopped")
        self._by_picture = not enough
        if self._by_picture and self._picture is None:
            return refused("no_picture", app=self._app.name)
        return self._reading()

    def end(self, task: str, outcome: Literal["done", "failed", "stopped"]) -> Result:
        if task != self._id or not task:
            return refused("no_task")
        self._id = ""
        self.stop.set()  # an action may still be running
        self._show("done", ENDS.get(outcome, ENDS["failed"]))
        return Result(True)

    def alive(self, task: str) -> Result:
        """The agent is still there. Called while an action may be running."""
        if task != self._id or not task:
            return refused("no_task")
        self._last_call = self._clock()
        return refused("stopped") if self.stop.is_set() else Result(True)

    def sweep(self) -> None:
        if self._id and self._clock() - self._last_call > SILENT_S:
            log.info("the agent went silent; the task ends")
            self.end(self._id, "stopped")

    # looking

    def look(self, task: str) -> Result:
        return self._problem(task) or self._look()

    def _look(self, code: str = "ok", **data) -> Result:
        self._read()
        return self._reading(code, **data)

    def _read(self) -> None:
        self._listed_hwnd = self._hwnd
        self._items = self._screen.items(self._hwnd)
        linked = any(i.kind == "link" and i.value for i in self._items)
        self._home = self._screen.home(self._hwnd) if linked else ""
        self._picture = self._take_picture()

    def _take_picture(self) -> Picture | None:
        # some apps draw nothing when asked for their picture; then the screen is copied, if they are in front
        return self._take(self._hwnd, from_screen=False) or self._take(self._hwnd, from_screen=True)

    def _reading(self, code: str = "ok", **data) -> Result:
        self._seen += 1
        p = self._picture
        shown = p and {"jpeg_b64": base64.b64encode(p.jpeg).decode(), "width": p.width, "height": p.height}
        return Result(code == "ok", code, {
            "task": self._id, "app": self._app.name, "seen": self._seen, "list": render(self._items),
            "picture": shown, **data})

    def _look_when_still(self) -> Result:
        """After an action: once two readings in a row are the same."""
        before = self._items, self._picture and self._picture.jpeg
        deadline = self._clock() + STILL_WAIT_S
        last = None
        while True:
            if problem := self._window_problem():
                return problem
            self._read()
            now = self._items, self._picture and self._picture.jpeg
            still = now if self._by_picture else self._items
            if still == last or self._clock() >= deadline or self.stop.is_set():
                break
            last = still
            self._sleep(POLL_S)
        if self._target and not self._quiet.covered(self._hwnd):
            self._cursor_at(self._target, f"กำลังดู {self._app.name}")
        return self._reading(**({"note": "nothing changed"} if now == before else {}))

    # what stands in the way

    def _problem(self, task: str, seen: int | None = None) -> Result | None:
        if task != self._id or not task:
            return refused("no_task")
        self._last_call = self._clock()
        if self.stop.is_set():
            return refused("stopped")
        if problem := self._window_problem():
            return problem
        if behind := self._behind():
            return behind
        if seen is not None and (seen != self._seen or self._hwnd != self._listed_hwnd):
            return self._look("stale")
        return None

    def _window_problem(self, *, check: bool = False) -> Result | None:
        """Follows the app into a window it opened, such as a dialog, but not into another one of yours."""
        windows = [w.hwnd for w in self._desktop.windows_of(self._app)]
        mine = [h for h in windows if h not in self._others] or windows
        if not mine:
            return refused("app_closed", app=self._app.name)
        if mine[0] != self._hwnd or check:
            self._hwnd = mine[0]
            if never(self._app, self._desktop.program(self._hwnd)):
                return refused("never_app", app=self._app.name)
            if self._desktop.is_admin(self._hwnd):
                return refused("admin_window", app=self._app.name)
        return None

    def _behind(self) -> Result | None:
        """With "wait" the caller asks again a little later: waiting here would keep every other command waiting."""
        if self._reachable():
            self._behind_since = None
            return None
        now = self._clock()
        if self._behind_since is None:
            self._behind_since = now
        if now - self._behind_since < BEHIND_WAIT_S:
            return refused("app_behind", app=self._app.name, wait=True)
        self._behind_since = None
        return refused("app_behind", app=self._app.name)

    def _reachable(self) -> bool:
        windows = self._desktop.windows_of(self._app)
        if self._by_picture:
            return self._desktop.front_window() in {w.hwnd for w in windows}
        return not any(w.minimised for w in windows if w.hwnd == self._hwnd)

    def _wait(self, done: Callable[[], bool], seconds: float) -> bool:
        deadline = self._clock() + seconds
        while not done():
            if self.stop.is_set() or self._clock() >= deadline:
                return False
            self._sleep(POLL_S)
        return True

    def _place(self) -> risk.Place:
        return risk.place(self._app, self._items, self._home)

    def _ask(self, item: Item, **data) -> Result:
        self._target = _middle(item)
        return refused("ask", app=self._app.name, name=" ".join(item.name.split()), **data)

    def waiting(self, task: str) -> None:
        """The cursor waits at what was just asked about."""
        if task == self._id and task:
            self._cursor_at(self._target, WAITING, waiting=True)

    # pressing

    def check_press(self, task: str, seen: int, n: int) -> Result:
        """Touches nothing. "ask" when you must say yes first."""
        return self._check_press(task, seen, n)[0]

    def _check_press(self, task: str, seen: int, n: int) -> tuple[Result, Item | None]:
        if problem := self._problem(task, seen):
            return problem, None
        if not 1 <= n <= len(self._items) or self._items[n - 1].kind == "text":
            return refused("bad_number"), None
        return self._judge(self._items[n - 1])

    def _judge(self, item: Item, stated: str = "") -> tuple[Result, Item | None]:
        if not self._screen.same(item):
            return self._look("stale"), None
        verdicts = {risk.judge(item, self._place()): item.name}
        if stated:
            verdicts.setdefault(risk.judge(Item("button", stated), self._place()), stated)
        if "never" in verdicts:
            return refused("never", name=verdicts["never"]), None
        if "ask" in verdicts:
            return self._ask(Item(item.kind, verdicts["ask"], rect=item.rect)), item
        return Result(True), item

    def press(self, task: str, seen: int, n: int) -> Result:
        """After check_press, and after your yes where that said "ask"."""
        verdict, item = self._check_press(task, seen, n)
        return self._press(item) if item else verdict

    def _press(self, item: Item) -> Result:
        def act() -> bool:
            if item.kind != "field":
                return self._screen.press(item)
            self._click(item)
            return True

        name = " ".join(item.name.split())
        shown = f'"{name}"' if item.kind not in ("item", "link", "field") and len(name) <= LOGGED_NAME else "(name not logged)"
        return self._act(f"press {item.kind} {shown}", _middle(item), f"กด {name}".strip(), act)

    def _now(self, item: Item) -> Item:
        """Where it is now: the app may have moved it since the list was read."""
        rect = self._screen.rect(item)
        return changed(item, rect=rect) if rect else item

    def _click(self, item: Item) -> None:
        self._screen.click(self._hwnd, *_middle(self._now(item)))

    def check_point(self, task: str, seen: int, x: float, y: float, name: str) -> Result:
        return self._check_point(task, seen, x, y, name)[0]

    def _check_point(self, task: str, seen: int, x: float, y: float, name: str):
        """The verdict, and what to press: a listed item, or a place on the screen."""
        if problem := self._problem(task, seen):
            return problem, None
        p = self._picture
        if p is None:
            return refused("no_picture"), None
        if not (0 <= x < p.width and 0 <= y < p.height):
            return refused("bad_number"), None
        at = p.to_screen(x, y)
        name = name.strip()
        if item := self._listed_at(at):
            return self._judge(item, name)
        if not self._points_allowed:
            self._target = at
            return refused("ask_points", app=self._app.name), None
        now = self._take_picture()
        if now is None or not picture.same_spot(p, now, x, y):
            return self._look("stale"), None
        spot = Item("button", name, rect=(*at, *at))
        verdict = risk.judge(spot, self._place())
        if verdict == "never":
            return refused("never", name=name), None
        return (self._ask(spot) if verdict == "ask" else Result(True)), at

    def _listed_at(self, at: tuple[int, int]) -> Item | None:
        under = [i for i in self._items if i.kind != "text"
                 and i.rect[0] <= at[0] < i.rect[2] and i.rect[1] <= at[1] < i.rect[3]]
        return min(under, key=lambda i: (i.rect[2] - i.rect[0]) * (i.rect[3] - i.rect[1]), default=None)

    def point(self, task: str, seen: int, x: float, y: float, name: str) -> Result:
        verdict, target = self._check_point(task, seen, x, y, name)
        if target is None:
            return verdict
        self._pointed = True
        if isinstance(target, Item):
            return self._press(target)

        def act() -> bool:
            if not self._reachable():
                return False
            self._screen.click(self._hwnd, *target)
            return True

        return self._act("point", target, f"กด {name.strip()}".strip(), act)

    def allow_points(self, task: str) -> None:
        """Your one yes for this task. From now on the app stays in front."""
        if task == self._id and task and not self.stop.is_set():
            self._points_allowed = self._by_picture = True
            self._desktop.bring_forward(self._hwnd)

    def scroll(self, task: str, seen: int, down: bool) -> Result:
        if problem := self._problem(task, seen):
            return problem
        return self._act("scroll", self._target, "เลื่อนดู", lambda: self._screen.scroll(self._hwnd, down), tap=False)

    def _act(self, what: str, at: tuple[int, int] | None, label: str, act: Callable[[], bool], *, tap=True) -> Result:
        began = self._clock()
        self._glide(at, label)
        if self.stop.is_set():
            return refused("stopped")
        in_front = self._desktop.front_window() == self._hwnd
        with nullcontext() if in_front else self._quiet.hold(self._hwnd):
            done = act()
            if tap and not self._quiet.covered(self._hwnd):
                self._show("tap")
        result = self._look_when_still()
        if not done and result.ok:
            result = Result(False, "failed", result.data)
        log.info("%s -> %s in %d ms", what, result.code, (self._clock() - began) * 1000)
        return result

    # writing

    def check_write(self, task: str, seen: int, n: int | None, text: str, enter: bool) -> Result:
        return self._check_write(task, seen, n, text, enter)[0]

    def _check_write(self, task: str, seen: int, n: int | None, text: str, enter: bool) -> tuple[Result, bool]:
        """The verdict, and whether to go on once you said yes."""
        if problem := self._problem(task, seen):
            return problem, False
        text = clean_text(text)
        if len(text) > MAX_TEXT:
            return refused("too_long"), False
        if not text and not enter:
            return refused("empty"), False
        where = self._place()
        field = self._field(n)
        if n is None and not self._pointed:
            return refused("not_a_field"), False
        if field is None and n is None:
            if not enter:
                return Result(True), True
            if where.chat:
                return refused("never"), False
            left, top = self._target or (0, 0)
            return self._ask(Item("field", "", rect=(left, top, left, top)), enter=True, replace=False), True
        if field is None:
            return refused("bad_number"), False
        if field.kind != "field":
            return refused("not_a_field"), False
        if field.password:
            return refused("password_field"), False
        if risk.in_terminal(field):
            return refused("never", name=field.name), False
        if not self._screen.same(field):
            return self._look("stale"), False
        replace = bool(text) and self._holds_other_text(field)
        if replace and risk.is_message_box(field):
            return refused("has_draft", name=field.name), False
        replace = replace and not risk.is_search(field)
        verdict = risk.judge_enter(field, where) if enter else "ok"
        if verdict == "never":
            return refused("never", name=field.name), False
        if replace or verdict == "ask":
            return self._ask(field, replace=replace, enter=verdict == "ask"), True
        return Result(True), True

    def _field(self, n: int | None) -> Item | None:
        """The one with that number. Without a number: the listed one it pointed at, or that has the text cursor."""
        if n is not None:
            return self._items[n - 1] if 1 <= n <= len(self._items) else None
        under = self._listed_at(self._target) if self._target else None
        if under and under.kind == "field":
            return under
        focus = self._desktop.focus() if self._desktop.front_window() == self._hwnd else None
        return next((i for i in self._items if focus and i.kind == "field" and i.rect == focus.rect), None)

    def _holds_other_text(self, field: Item) -> bool:
        return _plain(field.value) not in ("", _plain(field.name), self._written.get(field.name, ""))

    def write(self, task: str, seen: int, n: int | None, text: str, enter: bool) -> Result:
        """After check_write, and after your yes where that said "ask". `n` None: where the last point was."""
        verdict, go = self._check_write(task, seen, n, text, enter)
        if not go:
            return verdict
        began, text = self._clock(), clean_text(text)
        field = self._field(n)
        self._glide(_middle(field) if field else self._target, "กำลังพิมพ์")
        if self.stop.is_set():
            return refused("stopped")
        problem = self._write_quietly(field, text) if field and text and not enter else "failed"
        if problem == "failed":
            problem = self._write_in_front(field, text, enter)
        if field and text and not problem:
            self._written[field.name] = _plain(text)
        if problem in ("stopped", "user_busy"):
            result = refused(problem)
        elif problem == "stale":
            result = self._look("stale")
        else:
            result = self._look_when_still()
            if problem and result.ok:
                result = Result(False, problem, result.data)
        log.info("write %d characters -> %s in %d ms", len(text), result.code, (self._clock() - began) * 1000)
        return result

    def _write_quietly(self, field: Item, text: str) -> str | None:
        """What went wrong, or None."""
        if not self._app.quiet or self._quiet.covered(self._hwnd):
            return "failed"
        if self._changed_since(field):
            return "stale"
        with self._quiet.hold(self._hwnd):
            self._click(field)
            if self._changed_since(field):
                return "stale"
            return None if self._screen.set_value(field, text) else "failed"

    def _changed_since(self, field: Item) -> bool:
        """You wrote in it after the list was read. What was checked, and what you said yes to, was the old text."""
        now = self._screen.value(field)
        if now is None or field.password:
            return False
        empty = "", _plain(field.name)
        now, before = _plain(now), _plain(field.value)
        return now != before and not (now in empty and before in empty)

    def _write_in_front(self, field: Item | None, text: str, enter: bool) -> str | None:
        """What went wrong, or None. Waits for a moment when you are not typing yourself."""
        if not self._wait(lambda: self._quiet.idle_s() >= IDLE_S, IDLE_WAIT_S):
            return "stopped" if self.stop.is_set() else "user_busy"
        with self._quiet.borrow(self._hwnd) as came:
            if not came:
                return "failed"
            blind = field is None
            window = self._desktop.front_window(), self._desktop.front_process()
            if field and not (self._screen.focus(field) and self._wait(lambda: self._focus_is_in(field), POLL_S * 2)):
                self._click(field)
            self._wait(lambda: self._typer.field_problem(window, blind=blind) != "no_text_field", FIELD_WAIT_S)
            if problem := self._typer.field_problem(window, blind=blind):
                return problem
            if field and not self._focus_is_in(field):
                return "no_text_field"  # typing now would end up in another field
            if field and self._changed_since(field):
                return "stale"
            if blind and self._never_here(enter):
                return "never"
            if field and text and self._holds_text(field) and not self._screen.set_value(field, ""):
                return "failed"
            typed = self._typer.type(self._app, window, text, blind=blind)
            if not typed.ok:
                if typed.data.get("typed"):
                    self._sleep(LANDED_S)  # else the last letters land in your window
                return typed.code
            if enter:
                if self.stop.is_set():
                    return "stopped"
                if not self._typer.keys_free():
                    return "keys_held"
                if problem := self._typer.field_problem(window, blind=blind):
                    return problem
                if not self._screen.enter():
                    return "failed"
            self._let_it_land(field, text, enter)
        return None

    def _never_here(self, enter: bool) -> bool:
        """The app listed no such field, but the text cursor may still tell what it is in."""
        focus = self._desktop.focus()
        here = Item("field", focus.name) if focus else None
        return here is not None and (risk.in_terminal(here) or enter and risk.is_message_box(here))

    def _let_it_land(self, field: Item | None, text: str, enter: bool) -> None:
        """Keys wait in line until the app takes them. Your window coming back too soon would get the last ones."""
        now = self._screen.value(field) if field and text and not enter else None
        if now is None:
            self._sleep(LANDED_S)
        else:
            self._wait(lambda: _plain(text) in _plain(self._screen.value(field) or ""), LANDED_WAIT_S)

    def _focus_is_in(self, field: Item) -> bool:
        focus = self._desktop.focus()
        if focus is None:
            return False
        (l, t, r, b), (fl, ft, fr, fb) = focus.rect, self._now(field).rect
        return r <= l or b <= t or (min(r, fr) > max(l, fl) and min(b, fb) > max(t, ft))  # no size: it does not say

    @staticmethod
    def _holds_text(field: Item) -> bool:
        return _plain(field.value) not in ("", _plain(field.name))

    # the cursor

    def _glide(self, at: tuple[int, int] | None, label: str) -> None:
        """You see where it goes before anything happens there."""
        self._target = at or self._target
        self._cursor_at(self._target, label)
        self._sleep(GLIDE_S)

    def _cursor_at(self, at: tuple[int, int] | None, label: str, *, waiting: bool = False) -> None:
        if at is None or self._quiet.covered(self._hwnd):
            self._show("toast", label)
        else:
            self._show("point", *at, label, **({"waiting": True} if waiting else {}))

    def _show(self, call: str, *args, **kw) -> None:
        """The cursor is a courtesy: when it fails, the action still counts."""
        try:
            getattr(self._cursor, call)(*args, **kw)
        except Exception:
            log.exception("cursor failed")

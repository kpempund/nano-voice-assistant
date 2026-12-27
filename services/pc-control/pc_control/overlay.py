"""The window that shows Nano's cursor: above everything, clicks pass through, never takes focus,
and is left out of screen captures so Nano does not see its own cursor."""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
from ctypes import POINTER, c_int, c_void_p, wintypes

from pc_control.cursor import GLIDE_S, MARGIN, RIPPLE_S, Point, glide, pulse, render, render_ripple

log = logging.getLogger("pc_control")

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
shcore = ctypes.WinDLL("shcore")

_MonitorProc = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, POINTER(wintypes.RECT), wintypes.LPARAM)

user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, c_int, c_int, c_int, c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, c_void_p]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, c_int]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, c_int, c_int, c_int, c_int, wintypes.UINT]
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND, wintypes.HDC, POINTER(wintypes.POINT), POINTER(wintypes.SIZE), wintypes.HDC,
    POINTER(wintypes.POINT), wintypes.DWORD, c_void_p, wintypes.DWORD]
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, c_void_p, _MonitorProc, wintypes.LPARAM]
shcore.GetDpiForMonitor.argtypes = [wintypes.HMONITOR, c_int, POINTER(wintypes.UINT), POINTER(wintypes.UINT)]
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC, c_void_p, wintypes.UINT, POINTER(c_void_p), wintypes.HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]

# LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE
EX_STYLE = 0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000
WS_POPUP = 0x80000000
SW_SHOWNOACTIVATE, SW_HIDE = 4, 0
HWND_TOPMOST = -1
NOSIZE_NOMOVE_NOACTIVATE = 0x1 | 0x2 | 0x10
WDA_EXCLUDEFROMCAPTURE = 0x11
SPI_GETWORKAREA, SPI_GETCLIENTAREAANIMATION = 0x30, 0x1042

FADE_IN_S = 0.12
HOLD_S = 1.0  # after an action is done
FADE_OUT_S = 1.0
MAX_SHOWN_S = 75.0  # in case done() never comes; a question may wait a minute
RIPPLE_STEPS = 12
REMEMBER_S = 10.0  # glide from the last place if it was shown this recently
TOAST_ABOVE_TASKBAR = 60


def monitors() -> list[tuple[int, int, int, int]]:
    found = []

    def visit(_monitor, _dc, rect, _data):
        r = rect.contents
        found.append((r.left, r.top, r.right, r.bottom))
        return True

    user32.EnumDisplayMonitors(None, None, _MonitorProc(visit), 0)
    return found


def _scale_at(x: int, y: int) -> float:
    monitor = user32.MonitorFromPoint(wintypes.POINT(x, y), 2)  # nearest
    dpi_x, dpi_y = wintypes.UINT(), wintypes.UINT()
    if shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) != 0:
        return 1.0
    return dpi_x.value / 96


def _animations_on() -> bool:
    on = wintypes.BOOL(True)
    user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(on), 0)
    return bool(on.value)


class _Surface:
    """A layered window and the picture on it. Used by one thread only."""

    def __init__(self) -> None:
        self.hwnd = user32.CreateWindowExW(EX_STYLE, "Static", None, WS_POPUP, 0, 0, 1, 1, None, None, None, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE)
        self._screen = user32.GetDC(None)
        self._dc = gdi32.CreateCompatibleDC(self._screen)
        self._bitmap = None
        self._size = wintypes.SIZE(1, 1)

    def load(self, pixels: bytes, width: int, height: int) -> None:
        header = (ctypes.c_uint32 * 10)(40, width, ctypes.c_uint32(-height).value, 1 | (32 << 16))
        bits = c_void_p()
        bitmap = gdi32.CreateDIBSection(self._screen, header, 0, ctypes.byref(bits), None, 0)
        if not bitmap:
            raise ctypes.WinError(ctypes.get_last_error())
        ctypes.memmove(bits, pixels, len(pixels))
        gdi32.SelectObject(self._dc, bitmap)
        if self._bitmap:
            gdi32.DeleteObject(self._bitmap)
        self._bitmap, self._size = bitmap, wintypes.SIZE(width, height)

    def put(self, x: int, y: int, opacity: float) -> None:
        blend = (ctypes.c_ubyte * 4)(0, 0, round(255 * min(1.0, max(0.0, opacity))), 1)
        user32.UpdateLayeredWindow(
            self.hwnd, self._screen, ctypes.byref(wintypes.POINT(x, y)), ctypes.byref(self._size),
            self._dc, ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(blend), 2)

    def show(self) -> None:
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, NOSIZE_NOMOVE_NOACTIVATE)

    def hide(self) -> None:
        user32.ShowWindow(self.hwnd, SW_HIDE)

    def close(self) -> None:
        user32.DestroyWindow(self.hwnd)
        gdi32.DeleteDC(self._dc)
        if self._bitmap:
            gdi32.DeleteObject(self._bitmap)
        user32.ReleaseDC(None, self._screen)


class Overlay:
    def __init__(self) -> None:
        self.hwnd: int | None = None
        self.ripple_hwnd: int | None = None
        self.visible = False
        self.rippling = False
        self.position: Point | None = None  # where the tip is
        self._commands: queue.SimpleQueue = queue.SimpleQueue()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="cursor", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def point(self, x: int, y: int, label: str, *, waiting: bool = False) -> None:
        self._commands.put(("point", x, y, label, waiting))

    def tap(self) -> None:
        self._commands.put(("tap",))

    def toast(self, label: str) -> None:
        self._commands.put(("toast", label))

    def done(self, label: str = "") -> None:
        self._commands.put(("done", label))

    def close(self) -> None:
        self._commands.put(("close",))
        self._thread.join(timeout=2)

    def _run(self) -> None:
        try:
            surface, ripple = _Surface(), _Surface()
        except OSError:
            log.exception("no cursor window; carrying on without it")
            self._ready.set()
            return
        self.hwnd, self.ripple_hwnd = surface.hwnd, ripple.hwnd
        self._ready.set()
        show = _Show(self, surface, ripple)
        message = wintypes.MSG()
        try:
            while True:
                while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                    user32.DispatchMessageW(ctypes.byref(message))
                try:
                    command = self._commands.get(block=not self.visible, timeout=None if self.visible else 0.5)
                except queue.Empty:
                    command = None
                if command == ("close",):
                    return
                if command:
                    getattr(show, command[0])(*command[1:])
                elif self.visible:
                    show.frame()
                    dwmapi.DwmFlush()  # waits for the screen's next frame
        except Exception:
            log.exception("the cursor stopped; actions carry on without it")
        finally:
            self.visible = self.rippling = False
            surface.close()
            ripple.close()


class _Show:
    """What is on screen now. Runs on the cursor's thread."""

    def __init__(self, overlay: Overlay, surface: _Surface, ripple: _Surface) -> None:
        self._overlay = overlay
        self._surface = surface
        self._ripple = ripple
        self._ripple_began = 0.0
        self._pointer = self._waiting = self._moves = False
        self._scale = 1.0
        self._from: Point = (0, 0)
        self._to: Point = (0, 0)
        self._inset = (0, 0)  # from the picture's corner to the point it marks
        self._began = 0.0
        self._appeared = 0.0
        self._ends = 0.0  # when the fade-out starts
        self._last_seen = float("-inf")
        self._has_place = False

    def point(self, x: int, y: int, label: str, waiting: bool) -> None:
        now = time.monotonic()
        scale = _scale_at(x, y)
        known = self._has_place and now - self._last_seen < REMEMBER_S
        start = self._overlay.position if known else (x + round(60 * scale), y + round(45 * scale))
        inset = round(MARGIN * scale)
        self._begin(start, (x, y), (inset, inset), label, scale, pointer=True, waiting=waiting,
                    ends=now + MAX_SHOWN_S)
        self._has_place = True

    def toast(self, label: str) -> None:
        area = wintypes.RECT()
        user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(area), 0)  # of the main monitor
        scale = _scale_at(area.left, area.top)
        place = (area.left + area.right) // 2, area.bottom - round(TOAST_ABOVE_TASKBAR * scale)
        _, width, height = render(label, scale=scale, pointer=False)
        self._begin(place, place, (width // 2, height // 2), label, scale, pointer=False,
                    ends=time.monotonic() + HOLD_S)
        self._has_place = False

    def tap(self) -> None:
        if self._overlay.visible and self._pointer and _animations_on():
            self._ripple_began = time.monotonic()
            self._overlay.rippling = True
            self._draw_ripple()
            self._ripple.show()

    def _draw_ripple(self) -> None:
        progress = (time.monotonic() - self._ripple_began) / RIPPLE_S
        if progress >= 1:
            self._ripple.hide()
            self._overlay.rippling = False
            return
        pixels, side, _ = render_ripple(int(progress * RIPPLE_STEPS) / RIPPLE_STEPS, scale=self._scale,
                                        waiting=self._waiting)
        self._ripple.load(pixels, side, side)
        self._ripple.put(self._to[0] - side // 2, self._to[1] - side // 2, 1)

    def done(self, label: str = "") -> None:
        if label and not (self._overlay.visible and self._pointer):
            self.toast(label)
        elif label:
            self.point(*self._to, label, False)
        if self._overlay.visible:
            self._ends = min(self._ends, max(time.monotonic(), self._began) + HOLD_S)

    def _begin(self, start, end, inset, label, scale, *, pointer: bool, ends: float,
               waiting: bool = False) -> None:
        self._surface.load(*render(label, scale=scale, pointer=pointer, waiting=waiting))
        self._pointer, self._waiting, self._scale, self._moves = pointer, waiting, scale, _animations_on()
        now = time.monotonic()
        self._from, self._to, self._inset = start if self._moves else end, end, inset
        self._began, self._ends = now, ends
        if not self._overlay.visible:
            self._appeared = now
        self._overlay.visible = True
        self.frame()
        self._surface.show()

    def frame(self) -> None:
        now = time.monotonic()
        if now >= self._ends + FADE_OUT_S:
            self._surface.hide()
            self._ripple.hide()
            self._overlay.visible = self._overlay.rippling = False
            return
        opacity = min(1.0, (now - self._appeared) / FADE_IN_S, 1 - (now - self._ends) / FADE_OUT_S)
        if self._pointer and self._moves and now < self._ends:
            opacity = min(opacity, pulse(now - self._began - GLIDE_S))
        if self._overlay.rippling:
            self._draw_ripple()
        x, y = self._overlay.position = glide(self._from, self._to, now - self._began)
        self._surface.put(x - self._inset[0], y - self._inset[1], opacity)
        self._last_seen = now

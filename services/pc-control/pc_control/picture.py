"""A picture of one window, for the task's helper to look at."""

from __future__ import annotations

import ctypes
import io
from ctypes import c_int, c_void_p, wintypes
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageGrab, ImageStat

from pc_control.desktop import _pid, frame, user32, windows_above

gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

MAX_WIDTH = 1200
QUALITY = 60
SPOT, SPOT_CHANGED = 30, 12  # px around a point; mean difference per colour, of 255
EDGE = 8  # px two windows may overlap and still count as side by side
PW_RENDERFULLCONTENT = 2

user32.GetWindowDC.argtypes = [wintypes.HWND]
user32.GetWindowDC.restype = wintypes.HDC
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.IsHungAppWindow.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, c_int, c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.GetDIBits.argtypes = [
    wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, c_void_p, c_void_p, wintypes.UINT]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("rest", wintypes.DWORD * 7)]


@dataclass(frozen=True)
class Picture:
    jpeg: bytes
    scale: float  # screen pixels in one picture pixel
    origin: tuple[int, int]
    width: int
    height: int

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        return round(self.origin[0] + x * self.scale), round(self.origin[1] + y * self.scale)


def pack(image: Image.Image, origin: tuple[int, int]) -> Picture:
    scale = max(1.0, image.width / MAX_WIDTH)
    if scale > 1:
        image = image.resize((MAX_WIDTH, max(1, round(image.height / scale))))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=QUALITY)
    return Picture(out.getvalue(), scale, origin, image.width, image.height)


def is_empty(image: Image.Image) -> bool:
    """Some programs hand over one flat colour instead of their picture."""
    return max(ImageStat.Stat(image).stddev) < 1


def same_spot(a: Picture, b: Picture, x: float, y: float) -> bool:
    """Both pictures show the same thing around a point."""
    if (a.width, a.height, a.origin) != (b.width, b.height, b.origin):
        return False
    around = round(x) - SPOT, round(y) - SPOT, round(x) + SPOT, round(y) + SPOT
    one, two = (Image.open(io.BytesIO(p.jpeg)).convert("RGB").crop(around) for p in (a, b))
    return max(ImageStat.Stat(ImageChops.difference(one, two)).mean) < SPOT_CHANGED


def take(hwnd: int, *, from_screen: bool) -> Picture | None:
    if user32.IsIconic(hwnd) or user32.IsHungAppWindow(hwnd):
        return None
    image, origin = _copy(hwnd) if from_screen else _print(hwnd)
    return None if image is None or is_empty(image) else pack(image, origin)


def _copy(hwnd: int) -> tuple[Image.Image | None, tuple[int, int]]:
    rect = frame(hwnd)
    if not _clear(hwnd, rect):
        return None, rect[:2]
    try:
        image = ImageGrab.grab(rect, all_screens=True).convert("RGB")
    except OSError:  # the PC is locked
        return None, rect[:2]
    # a window that came over it meanwhile may be in the picture
    return (image if _clear(hwnd, rect) else None), rect[:2]


def _clear(hwnd: int, rect: tuple[int, int, int, int]) -> bool:
    """In front, and nothing of another program is over it."""
    if _pid(user32.GetForegroundWindow() or 0) != _pid(hwnd):
        return False
    for other in windows_above(hwnd):
        l, t, r, b = frame(other)
        across, down = min(r, rect[2]) - max(l, rect[0]), min(b, rect[3]) - max(t, rect[1])
        if across > EDGE and down > EDGE and _pid(other) != _pid(hwnd):
            return False
    return True


def _print(hwnd: int) -> tuple[Image.Image | None, tuple[int, int]]:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0:
        return None, (r.left, r.top)
    window = user32.GetWindowDC(hwnd)
    memory = gdi32.CreateCompatibleDC(window)
    bitmap = gdi32.CreateCompatibleBitmap(window, w, h)
    old = gdi32.SelectObject(memory, bitmap)
    try:
        drawn = user32.PrintWindow(hwnd, memory, PW_RENDERFULLCONTENT)
        gdi32.SelectObject(memory, old)  # GetDIBits wants the bitmap out of the device context
        info = _BitmapInfo(40, w, -h, 1, 32)
        pixels = ctypes.create_string_buffer(w * h * 4)
        if not drawn or not gdi32.GetDIBits(memory, bitmap, 0, h, pixels, ctypes.byref(info), 0):
            return None, (r.left, r.top)
        return Image.frombuffer("RGB", (w, h), pixels, "raw", "BGRX", 0, 1), (r.left, r.top)
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(hwnd, window)

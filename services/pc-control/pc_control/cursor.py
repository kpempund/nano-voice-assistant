"""What Nano's cursor looks like and how it moves. Drawing only; overlay.py puts it on the screen."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

TEAL = (0x45, 0xD6, 0xCF)  # the accent colour of Nano's web page
AMBER = (0xFF, 0xB4, 0x54)  # waiting for your answer
TAG = (4, 10, 18, 225)
INK = (0xEA, 0xF5, 0xFF, 255)
FONT = Path(__file__).with_name("fonts") / "IBMPlexSansThai-Medium.ttf"  # the web page's Thai font

GLIDE_S = 0.25
RIPPLE_S = 0.35
RIPPLE_FROM, RIPPLE_TO = 5, 20  # radius
PULSE_AFTER_S, PULSE_S, PULSE_TO = 0.6, 1.6, 0.75
SMOOTH = 4  # drawn this many times larger, then shrunk
# All sizes below are for 100 % display scaling.
MARGIN = 8  # room for the shadow; also where the tip sits inside the picture
ARROW = ((0, 0), (5.6, 21), (9.4, 12.6), (19.5, 8.8))
TAG_OFFSET = 20  # from the tip
TAG_HEIGHT = 22
TAG_PADDING = 9
FONT_SIZE = 12.5
MAX_WIDTH = 360

Point = tuple[int, int]


class Cursor(Protocol):
    """Every call returns at once."""

    def point(self, x: int, y: int, label: str, *, waiting: bool = False) -> None: ...  # stays until done()
    def tap(self) -> None: ...  # a ripple where it points
    def toast(self, label: str) -> None: ...  # a label with no place on screen
    def done(self, label: str = "") -> None: ...
    def close(self) -> None: ...


class NullCursor:
    def point(self, x: int, y: int, label: str, *, waiting: bool = False) -> None: ...
    def tap(self) -> None: ...
    def toast(self, label: str) -> None: ...
    def done(self, label: str = "") -> None: ...
    def close(self) -> None: ...


def glide(start: Point, end: Point, elapsed: float, duration: float = GLIDE_S) -> Point:
    if elapsed >= duration:
        return end
    left = (1 - elapsed / duration) ** 3
    return round(end[0] + (start[0] - end[0]) * left), round(end[1] + (start[1] - end[1]) * left)


def pulse(since_arrival: float) -> float:
    """Opacity while Nano is thinking."""
    if since_arrival <= PULSE_AFTER_S:
        return 1.0
    swing = (1 - math.cos(2 * math.pi * (since_arrival - PULSE_AFTER_S) / PULSE_S)) / 2
    return 1 - (1 - PULSE_TO) * swing


def _for_windows(image: Image.Image) -> tuple[bytes, int, int]:
    """BGRA with the colours already multiplied by the alpha."""
    red, green, blue, alpha = image.split()
    premultiplied = [ImageChops.multiply(channel, alpha) for channel in (blue, green, red)]
    return Image.merge("RGBA", (*premultiplied, alpha)).tobytes(), image.width, image.height


@lru_cache(maxsize=64)
def render_ripple(progress: float, *, scale: float, waiting: bool) -> tuple[bytes, int, int]:
    """One ring that widens and fades; its middle is the point that was pressed."""
    side = round(2 * (RIPPLE_TO + 2) * scale)
    big = side * SMOOTH
    image = Image.new("RGBA", (big, big), (*(AMBER if waiting else TEAL), 0))
    radius = (RIPPLE_FROM + (RIPPLE_TO - RIPPLE_FROM) * (1 - (1 - progress) ** 2)) * scale * SMOOTH
    ring = [big / 2 - radius, big / 2 - radius, big / 2 + radius, big / 2 + radius]
    colour = (*(AMBER if waiting else TEAL), round(200 * (1 - progress)))
    ImageDraw.Draw(image).ellipse(ring, outline=colour, width=round(1.6 * scale * SMOOTH))
    return _for_windows(image.resize((side, side), Image.Resampling.LANCZOS))


def _fit(label: str, font: ImageFont.FreeTypeFont, width: float) -> str:
    if font.getlength(label) <= width:
        return label
    while label and font.getlength(label + "…") > width:
        label = label[:-1]
    return label.rstrip() + "…"


@lru_cache(maxsize=32)
def render(label: str, *, scale: float, pointer: bool, waiting: bool = False) -> tuple[bytes, int, int]:
    colour = AMBER if waiting else TEAL
    k = scale * SMOOTH
    font = ImageFont.truetype(str(FONT), round(FONT_SIZE * k))
    left = MARGIN + (TAG_OFFSET if pointer else 0)
    label = _fit(label, font, (MAX_WIDTH - left - MARGIN - 2 * TAG_PADDING) * k)
    tag_width = font.getlength(label) / k + 2 * TAG_PADDING
    width, height = left + tag_width + MARGIN, left + TAG_HEIGHT + MARGIN

    image = Image.new("RGBA", (round(width * k), round(height * k)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if pointer:
        arrow = [((x + MARGIN) * k, (y + MARGIN) * k) for x, y in ARROW]
        draw.polygon(arrow, fill=colour)
        draw.line([*arrow, *arrow[:2]], fill=colour, width=round(1.1 * k), joint="curve")  # softens the corners
    draw.rounded_rectangle(
        [left * k, left * k, (left + tag_width) * k, (left + TAG_HEIGHT) * k], 5 * k, fill=TAG,
        outline=AMBER if waiting else None, width=round(1.2 * k))
    draw.text(((left + TAG_PADDING) * k, (left + TAG_HEIGHT / 2) * k), label, font=font, fill=INK, anchor="lm")

    shadow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    shadow.putalpha(image.getchannel("A").filter(ImageFilter.GaussianBlur(2.5 * k)).point(lambda a: int(a * 0.35)))
    image = Image.alpha_composite(shadow, image)
    return _for_windows(image.resize((round(width * scale), round(height * scale)), Image.Resampling.LANCZOS))

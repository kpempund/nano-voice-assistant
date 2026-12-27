import pytest
from PIL import Image

from pc_control.picture import Picture, is_empty, pack


@pytest.mark.parametrize("size,origin,point,screen", [
    ((800, 600), (100, 50), (10, 20), (110, 70)),          # small windows keep their size
    ((2400, 1200), (-1928, -7), (600, 300), (-728, 593)),  # a monitor left of the main one, shrunk by half
    ((1800, 900), (0, 0), (1200, 600), (1800, 900)),
])
def test_picture_points_map_back_to_the_screen(size, origin, point, screen):
    assert pack(Image.new("RGB", size, "red"), origin).to_screen(*point) == screen


def test_a_picture_is_at_most_1200_wide():
    p = pack(Image.new("RGB", (3840, 2160), "red"), (0, 0))
    assert (p.width, p.height) == (1200, 675) and p.jpeg[:2] == b"\xff\xd8"


def test_a_flat_picture_is_empty():
    assert is_empty(Image.new("RGB", (300, 200), (18, 18, 18)))
    drawn = Image.new("RGB", (300, 200), "black")
    drawn.paste("white", (10, 10, 100, 60))
    assert not is_empty(drawn)

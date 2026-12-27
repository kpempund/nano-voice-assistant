import pytest
from PIL import Image

from pc_control.cursor import TEAL, glide, render
from tests.fakes import FakeCursor, FakeDesktop, FakeKeyboard, FakeMedia, FakeVolume, actions, ready


def test_glide_starts_ends_and_never_overshoots():
    a, b = (-1900, 100), (500, 900)  # monitors on the left have negative coordinates
    points = [glide(a, b, t / 100) for t in range(0, 40)]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    assert (points[0], points[-1]) == (a, b)
    assert xs == sorted(xs) and ys == sorted(ys)


def test_glide_takes_a_quarter_second():
    assert glide((0, 0), (1000, 0), 0.2)[0] < 1000
    assert glide((0, 0), (1000, 0), 0.25) == (1000, 0)


def test_render_scales_with_the_monitor():
    _, w1, h1 = render("กำลังพิมพ์", scale=1.0, pointer=True)
    _, w2, h2 = render("กำลังพิมพ์", scale=1.5, pointer=True)
    assert abs(w2 / w1 - 1.5) < 0.05 and abs(h2 / h1 - 1.5) < 0.05


def test_a_long_label_is_cut():
    short = render("ก" * 20, scale=1.0, pointer=True)[1]
    assert short < render("ก" * 200, scale=1.0, pointer=True)[1] <= 360


def picture(**kw):
    data, w, h = render("หยุดเพลง", scale=1.0, **kw)
    return Image.frombuffer("RGBA", (w, h), data, "raw", "BGRA", 0, 1)


def test_only_the_pointer_is_teal():
    def count(im):
        return sum(1 for p in im.get_flattened_data() if p[3] > 250 and all(abs(a - b) < 7 for a, b in zip(p, TEAL)))

    assert count(picture(pointer=True)) > 50
    assert count(picture(pointer=False)) == 0


def test_the_arrow_has_no_dark_edge():
    im = picture(pointer=True).crop((0, 0, 27, 27))  # above and left of the tag
    solid_dark = [p for p in im.get_flattened_data() if p[3] > 200 and max(p[:3]) < 60]
    assert solid_dark == []


def test_colours_are_premultiplied():
    data, w, h = render("ก", scale=1.0, pointer=True)
    assert all(max(data[i:i + 3]) <= data[i + 3] for i in range(0, len(data), 4))


SPOTIFY = {"Spotify.exe": [7]}


@pytest.mark.parametrize("parts,call,want", [
    (lambda: {"desktop": FakeDesktop(windows=SPOTIFY)}, ("open_app", "spotify"), [("point", 400, 300, "เปิด Spotify"), ("done",)]),
    (lambda: {"media": FakeMedia(spotify=True)}, ("media", "pause"), [("toast", "หยุดเพลง")]),
    (lambda: {"media": FakeMedia(spotify=False, current="spotify")}, ("media", "play"), [("toast", "เล่นเพลง")]),
    (lambda: {"media": FakeMedia(spotify=True)}, ("media", "next"), [("toast", "เพลงถัดไป")]),
    (lambda: {"media": FakeMedia(spotify=True)}, ("media", "previous"), [("toast", "เพลงก่อนหน้า")]),
    (lambda: {"volume": FakeVolume(50)}, ("volume", "set", 40), [("toast", "เสียง 40%")]),
    (lambda: {"volume": FakeVolume(50)}, ("volume", "up"), [("toast", "เสียง 60%")]),
    (lambda: {"volume": FakeVolume(50)}, ("volume", "mute"), [("toast", "ปิดเสียง")]),
    (lambda: {"volume": FakeVolume(50, muted=True)}, ("volume", "unmute"), [("toast", "เปิดเสียง 50%")]),
    (lambda: {"media": FakeMedia()}, ("media", "pause"), []),
    (lambda: {"desktop": FakeDesktop(missing=True)}, ("open_app", "spotify"), []),
])
def test_what_each_action_shows(parts, call, want):
    cursor = FakeCursor()
    getattr(actions(cursor=cursor, **parts()), call[0])(*call[1:])
    assert cursor.shown == want


def test_typing_points_at_the_field_until_it_is_done():
    cursor, k = FakeCursor(), FakeKeyboard()
    d = ready("Code.exe", keyboard=k, rect=(100, 200, 500, 240))
    k.on_send = lambda: cursor.shown.append("typed")
    actions(cursor=cursor, keyboard=k, desktop=d).type_text("vscode", "ก")
    assert cursor.shown == [("point", 160, 220, "กำลังพิมพ์"), "typed", ("done",)]


def test_a_refused_field_shows_nothing():
    cursor, k = FakeCursor(), FakeKeyboard()
    actions(cursor=cursor, keyboard=k, desktop=ready("Code.exe", focus=None)).type_text("vscode", "ก")
    assert cursor.shown == []


def test_a_broken_cursor_never_breaks_an_action():
    assert actions(media=FakeMedia(spotify=True), cursor=FakeCursor(broken=True)).media("pause").ok

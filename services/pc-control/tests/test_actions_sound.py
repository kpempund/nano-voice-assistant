import pytest

from tests.fakes import FakeMedia, FakeVolume, actions


def test_pause_pauses_everything_that_is_playing():
    m = FakeMedia(chrome=True, spotify=True, vlc=False)
    assert actions(media=m).media("pause").ok
    assert m.sent == [("chrome", "pause"), ("spotify", "pause")]


def test_pause_when_already_paused_sends_nothing():
    m = FakeMedia(spotify=False)
    assert actions(media=m).media("pause").code == "nothing_playing"
    assert m.sent == []


def test_play_resumes_what_nano_paused():
    m = FakeMedia(chrome=False, spotify=True, current="chrome")
    a = actions(media=m)
    a.media("pause")
    m.sent.clear()
    assert a.media("play").ok
    assert m.sent == [("spotify", "play")]


def test_play_ignores_a_paused_app_that_has_since_closed():
    m = FakeMedia(chrome=False, spotify=True, current="chrome")
    a = actions(media=m)
    a.media("pause")
    m.sent.clear()
    del m.playing["spotify"]
    a.media("play")
    assert m.sent == [("chrome", "play")]


def test_play_without_history_uses_windows_current_one():
    m = FakeMedia(chrome=False, spotify=False, current="chrome")
    actions(media=m).media("play")
    assert m.sent == [("chrome", "play")]


def test_play_when_already_playing_is_ok_and_sends_nothing():
    m = FakeMedia(spotify=True)
    assert actions(media=m).media("play").ok
    assert m.sent == []


@pytest.mark.parametrize("command", ["next", "previous"])
def test_track_changes_go_to_the_app_that_is_playing(command):
    m = FakeMedia(chrome=False, spotify=True, current="chrome")
    assert actions(media=m).media(command).ok
    assert m.sent == [("spotify", command)]


def test_next_while_paused_goes_to_the_current_app():
    m = FakeMedia(chrome=False, spotify=False, current="spotify")
    actions(media=m).media("next")
    assert m.sent == [("spotify", "next")]


@pytest.mark.parametrize("command", ["play", "pause", "next", "previous"])
def test_no_session(command):
    assert actions(media=FakeMedia()).media(command).code == "nothing_playing"


def test_an_app_that_refuses_is_a_failure():
    assert actions(media=FakeMedia(spotify=True, refuses=True)).media("pause").code == "failed"


def test_unknown_commands_are_refused():
    m, v = FakeMedia(spotify=True), FakeVolume(50)
    assert actions(media=m).media("stop").code == "bad_command"
    assert actions(volume=v).volume("louder").code == "bad_command"
    assert (m.sent, v.level) == ([], 50)


@pytest.mark.parametrize("start,command,level,want", [
    (50, "up", None, 60), (95, "up", None, 100), (5, "down", None, 0),
    (50, "set", 30, 30), (50, "set", 0, 0), (50, "set", 100, 100)])
def test_volume(start, command, level, want):
    v = FakeVolume(start)
    r = actions(volume=v).volume(command, level)
    assert (r.ok, v.level, r.data["level"]) == (True, want, want)


@pytest.mark.parametrize("command,level", [("up", None), ("set", 40)])
def test_making_sound_also_unmutes(command, level):
    v = FakeVolume(50, muted=True)
    actions(volume=v).volume(command, level)
    assert v.muted is False


def test_turning_down_stays_muted():
    v = FakeVolume(50, muted=True)
    actions(volume=v).volume("down")
    assert v.muted is True


@pytest.mark.parametrize("command,muted", [("mute", True), ("unmute", False)])
def test_mute_keeps_the_level(command, muted):
    v = FakeVolume(50, muted=not muted)
    r = actions(volume=v).volume(command)
    assert (v.level, v.muted, r.data) == (50, muted, {"level": 50, "muted": muted})


@pytest.mark.parametrize("level", [None, -1, 101])
def test_set_needs_a_level_from_0_to_100(level):
    v = FakeVolume(50)
    assert actions(volume=v).volume("set", level).code == "bad_level"
    assert v.level == 50

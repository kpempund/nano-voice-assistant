import pytest

from tests.fakes import APPS, FakeDesktop, actions


def test_running_app_is_brought_forward_not_started_again():
    d = FakeDesktop(windows={"Spotify.exe": [7]})
    r = actions(desktop=d).open_app("สปอติฟาย")
    assert r.ok and r.data == {"app": "Spotify", "started": False}
    assert d.started == [] and d.fronted == [7]


def test_starts_then_brings_forward():
    d = FakeDesktop(appears_after=2.9, process="Spotify.exe")
    r = actions(desktop=d).open_app("spotify")
    assert r.ok and r.data["started"] is True
    assert d.started == [APPS["spotify"].start] and len(d.fronted) == 1


def test_the_window_used_last_wins():
    d = FakeDesktop(windows={"Code.exe": [3, 9]})
    actions(desktop=d).open_app("vscode")
    assert d.fronted == [3]


@pytest.mark.parametrize("make,code", [
    (lambda: FakeDesktop(missing=True), "not_installed"),
    (lambda: FakeDesktop(appears_after=60, process="Spotify.exe"), "open_timeout"),
    (lambda: FakeDesktop(windows={"Spotify.exe": [7]}, refuses_front=True), "front_refused"),
    (lambda: FakeDesktop(windows={"Spotify.exe": [7]}, admin={7}), "admin_window"),
])
def test_failures_name_the_app(make, code):
    r = actions(desktop=make()).open_app("spotify")
    assert (r.ok, r.code, r.data) == (False, code, {"app": "Spotify"})


def test_waits_ten_seconds_at_most():
    d = FakeDesktop(appears_after=60, process="Spotify.exe")
    actions(desktop=d).open_app("spotify")
    assert 10 <= d.clock.now < 10.5


def test_the_taskbar_flashes_when_windows_refuses():
    d = FakeDesktop(windows={"Spotify.exe": [7]}, refuses_front=True)
    actions(desktop=d).open_app("spotify")
    assert d.flashed == [7]


def test_unlisted_app_never_reaches_windows():
    d = FakeDesktop()
    assert actions(desktop=d).open_app("powershell").code == "unknown_app"
    assert d.calls == []


def test_stop_ends_the_wait_for_a_slow_app():
    d = FakeDesktop(appears_after=5, process="Spotify.exe")
    a = actions(desktop=d)
    sleep = d.clock.sleep

    def sleep_then_stop(seconds):
        sleep(seconds)
        a.cancel()

    a._sleep = sleep_then_stop
    r = a.open_app("spotify")
    assert (r.code, r.data, d.fronted) == ("stopped", {"app": "Spotify"}, [])
    assert d.clock.now < 1


def test_a_stop_from_before_does_not_block_opening():
    d = FakeDesktop(appears_after=2, process="Spotify.exe")
    a = actions(desktop=d)
    a.cancel()
    assert a.open_app("spotify").ok


class Splash(FakeDesktop):
    """Its first window makes way for the real one, as LINE's does when it comes from the tray."""

    def bring_forward(self, hwnd):
        if hwnd == 1:
            self.open[self.process] = [2]
            return False
        return self.clock.now > self.appears_after + 0.5 and super().bring_forward(hwnd)


def test_an_app_that_is_still_starting_gets_time_to_come_forward():
    desktop = Splash(process="Spotify.exe", appears_after=1)
    result = actions(desktop=desktop).open_app("spotify")
    assert result.ok and desktop.front_hwnd == 2 and desktop.flashed == []


def test_an_app_that_never_comes_forward_after_starting():
    desktop = FakeDesktop(process="Spotify.exe", appears_after=1, refuses_front=True)
    result = actions(desktop=desktop).open_app("spotify")
    assert result.code == "front_refused" and desktop.flashed == [1] and desktop.clock.now < 6

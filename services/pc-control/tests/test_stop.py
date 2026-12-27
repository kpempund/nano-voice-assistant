import pytest

from pc_control.stop import EscWatcher, StopFlag


def watch(presses, *, held=0.05, until=5.0):
    """Runs the watcher over simulated time; `presses` are the moments Esc goes down."""
    now = [0.0]
    stop = StopFlag()
    watcher = EscWatcher(stop, key_down=lambda: any(p <= now[0] < p + held for p in presses), clock=lambda: now[0])
    while now[0] < until:
        watcher.poll()
        now[0] = round(now[0] + 0.02, 2)
    return stop.is_set()


@pytest.mark.parametrize("presses,stopped", [
    ([0, 0.6], True), ([0, 1.4], False), ([0], False), ([], False), ([0, 1.4, 2.0], True)])
def test_esc_twice_within_a_second(presses, stopped):
    assert watch(presses) is stopped


def test_holding_esc_is_one_press():
    assert watch([0], held=3) is False


def test_escape_twice_sets_every_flag():
    now, one, two = [0.0], StopFlag(), StopFlag()
    watcher = EscWatcher(one, two, key_down=lambda: now[0] in (0.0, 0.4), clock=lambda: now[0])
    for now[0] in (0.0, 0.2, 0.4):
        watcher.poll()
    assert one.is_set() and two.is_set()

"""Against the real sound card and media sessions. Puts the volume back afterwards."""

import pytest

from pc_control.media import Media
from pc_control.volume import Volume

pytestmark = pytest.mark.desktop


def test_volume_round_trip():
    volume = Volume()
    level, muted = volume.get()
    other = level - 10 if level >= 10 else level + 10
    try:
        volume.set_level(other)
        volume.set_muted(not muted)
        assert volume.get() == (other, not muted)
    finally:
        volume.set_level(level)
        volume.set_muted(muted)
    assert volume.get() == (level, muted)


def test_sessions_can_be_read():
    for session in Media().sessions():
        assert session.app and isinstance(session.playing, bool)

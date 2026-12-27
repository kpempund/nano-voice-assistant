"""The main volume of the current output device."""

from __future__ import annotations

from pycaw.pycaw import AudioUtilities


class Volume:
    @property
    def _endpoint(self):
        return AudioUtilities.GetSpeakers().EndpointVolume  # looked up each time: headphones come and go

    def get(self) -> tuple[int, bool]:
        endpoint = self._endpoint
        return round(endpoint.GetMasterVolumeLevelScalar() * 100), bool(endpoint.GetMute())

    def set_level(self, level: int) -> None:
        self._endpoint.SetMasterVolumeLevelScalar(level / 100, None)

    def set_muted(self, muted: bool) -> None:
        self._endpoint.SetMute(int(muted), None)

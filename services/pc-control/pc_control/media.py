"""Windows' media sessions: the same thing the keyboard's play and pause keys talk to."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as SessionManager,
)
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
)

_METHODS = {
    "play": "try_play_async",
    "pause": "try_pause_async",
    "next": "try_skip_next_async",
    "previous": "try_skip_previous_async",
}


@dataclass(frozen=True)
class MediaSession:
    app: str
    playing: bool


def _is_playing(session) -> bool:
    return session.get_playback_info().playback_status == Status.PLAYING


class Media:
    def sessions(self) -> list[MediaSession]:
        return asyncio.run(self._sessions())

    def current(self) -> str | None:
        return asyncio.run(self._current())

    def send(self, app: str, command: str) -> bool:
        return asyncio.run(self._send(app, command))

    async def _sessions(self) -> list[MediaSession]:
        manager = await SessionManager.request_async()
        return [MediaSession(s.source_app_user_model_id, _is_playing(s)) for s in manager.get_sessions()]

    async def _current(self) -> str | None:
        session = (await SessionManager.request_async()).get_current_session()
        return session.source_app_user_model_id if session else None

    async def _send(self, app: str, command: str) -> bool:
        manager = await SessionManager.request_async()
        sessions = [s for s in manager.get_sessions() if s.source_app_user_model_id == app]
        playing = [s for s in sessions if _is_playing(s)]
        # one app can have several sessions, such as two browser windows
        targets = playing if command == "pause" else (playing or sessions)[:1]
        done = [await getattr(s, _METHODS[command])() for s in targets]
        return bool(done) and all(done)

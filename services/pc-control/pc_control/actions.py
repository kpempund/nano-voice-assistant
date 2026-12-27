"""The rules of every action. No Windows calls here: those live in the parts passed in."""

from __future__ import annotations

from pc_control.apps import App
from pc_control.result import Result, refused

VOLUME_STEP = 10
MEDIA_COMMANDS = ("play", "pause", "next", "previous")


class Actions:
    def __init__(self, *, apps: dict[str, App], media=None, volume=None) -> None:
        self._apps = apps
        self._media = media
        self._volume = volume
        self._paused_by_nano: list[str] = []

    def media(self, command: str) -> Result:
        if command not in MEDIA_COMMANDS:
            return refused("bad_command")
        sessions = self._media.sessions()
        playing = list(dict.fromkeys(s.app for s in sessions if s.playing))
        if command == "pause":
            targets = playing
        elif command == "play":
            open_now = {s.app for s in sessions}
            targets = [app for app in self._paused_by_nano if app in open_now and app not in playing]
            if not targets and playing:
                return Result(True)
        else:
            targets = playing[:1]
        if not targets and command != "pause":
            current = self._media.current()
            targets = [current] if current else []
        if not targets:
            return refused("nothing_playing")
        if command == "pause":
            self._paused_by_nano = targets
        elif command == "play":
            self._paused_by_nano = []
        done = [self._media.send(app, command) for app in targets]
        return Result(True) if all(done) else refused("failed")

    def volume(self, command: str, level: int | None = None) -> Result:
        now, muted = self._volume.get()
        if command == "set":
            if level is None or not 0 <= level <= 100:
                return refused("bad_level")
            target = level
        elif command in ("up", "down"):
            target = min(100, max(0, now + (VOLUME_STEP if command == "up" else -VOLUME_STEP)))
        elif command in ("mute", "unmute"):
            target = now
        else:
            return refused("bad_command")
        if target != now:
            self._volume.set_level(target)
        wants_mute = {"mute": True, "down": muted}.get(command, False)
        if wants_mute != muted:
            self._volume.set_muted(wants_mute)
        return Result(True, data={"level": target, "muted": wants_mute})

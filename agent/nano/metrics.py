"""Per-turn latency marks for the PTT pipeline (design §5.5)."""

from __future__ import annotations

import time
from typing import Literal

Mark = Literal["release", "transcript", "first_audio"]


class TurnTimer:
    def __init__(self) -> None:
        self._marks: dict[str, float] = {}

    def mark(self, name: Mark, t: float | None = None) -> None:
        t = time.perf_counter() if t is None else t
        if name == "release":
            self._marks = {}
        self._marks[name] = t

    def has(self, name: Mark) -> bool:
        return name in self._marks

    def since(self, name: Mark) -> int | None:
        """Milliseconds since the mark, or None when it was not made this turn."""
        if name not in self._marks:
            return None
        return round((time.perf_counter() - self._marks[name]) * 1000)

    def summary(self) -> dict[str, int]:
        m = self._marks
        out: dict[str, int] = {}
        if "release" in m and "transcript" in m:
            out["asr_ms"] = round((m["transcript"] - m["release"]) * 1000)
        if "release" in m and "first_audio" in m:
            out["total_ms"] = round((m["first_audio"] - m["release"]) * 1000)
        return out

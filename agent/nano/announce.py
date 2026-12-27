"""Things Nano says by itself, once nobody is talking."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)


class Announcer:
    def __init__(self, session, *, holding: Callable[[], bool], poll_s: float = 0.2, max_wait_s: float = 60.0,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self._session = session
        self._holding = holding
        self._poll_s = poll_s
        self._max_wait_s = max_wait_s
        self._clock = clock
        self._sleep = sleep
        self._queue: asyncio.Queue = asyncio.Queue()
        self._task = asyncio.create_task(self._run(), name="announcer")

    def say(self, instructions: str) -> None:
        """In the model's own words. It may carry text from an app, so this reply cannot use tools."""
        self._queue.put_nowait((
            lambda: self._session.generate_reply(instructions=instructions, tool_choice="none"),
            lambda: True, lambda: None))

    def speak(self, text: str, *, still: Callable[[], bool] = lambda: True,
              heard: Callable[[], None] = lambda: None) -> None:
        """Word for word, unless `still` says it no longer matters. `heard` is called when the words are over."""
        self._queue.put_nowait((lambda: self._session.say(text), still, heard))

    def _quiet(self) -> bool:
        return not self._holding() and self._session.agent_state not in ("speaking", "thinking")

    async def _run(self) -> None:
        while True:
            start, still, heard = await self._queue.get()
            until = self._clock() + self._max_wait_s
            while still() and not self._quiet() and self._clock() < until:
                await self._sleep(self._poll_s)
            if not still():
                continue
            if not self._quiet():
                log.info("nothing said: it was never quiet")
                continue
            try:
                speech = start()
                if speech is not None:  # the next one waits for this one
                    async with asyncio.timeout(self._max_wait_s):
                        await speech.wait_for_playout()
                heard()
            except Exception:
                log.warning("could not speak", exc_info=True)

    async def aclose(self) -> None:
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)

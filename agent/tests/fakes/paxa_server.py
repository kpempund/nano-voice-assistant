"""In-process fake of Paxa's `WS /v1/tts/live` (start/text/flush/cancel/end protocol)."""

from __future__ import annotations

import json
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

# 24 kHz pcm16 mono: 4800 bytes = 100 ms
CHUNK = b"\x01\x00" * 2400


class FakePaxaServer:
    """Records `headers`, `starts`, `legs` (text per flush), `cancels` and `closed` connections.

    Each flush answers with `chunks_per_leg` binary frames, then `flushed`. `end` answers `done`.
    `error_on_start` makes the server reject the session like a rate-limited account would.
    """

    def __init__(
        self,
        *,
        chunks_per_leg: int = 2,
        leg_delay: float = 0.0,
        error_on_start: dict[str, Any] | None = None,
    ) -> None:
        self.chunks_per_leg = chunks_per_leg
        self.leg_delay = leg_delay
        self.error_on_start = error_on_start
        self.headers: list[dict[str, str]] = []
        self.starts: list[dict[str, Any]] = []
        self.legs: list[str] = []
        self.cancels = 0
        self.connections = 0
        self.closed = 0
        self.url = ""
        self._server: Server | None = None

    async def __aenter__(self) -> FakePaxaServer:
        self._server = await serve(self._handler, "127.0.0.1", 0)
        self.url = f"ws://127.0.0.1:{self._server.sockets[0].getsockname()[1]}/v1/tts/live"
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._server is not None
        self._server.close()
        await self._server.wait_closed()

    async def _handler(self, ws: ServerConnection) -> None:
        import asyncio

        self.connections += 1
        self.headers.append({k.lower(): v for k, v in ws.request.headers.items()})
        buffer = ""
        leg: asyncio.Task | None = None

        async def run_leg() -> None:
            if self.leg_delay:
                await asyncio.sleep(self.leg_delay)
            for _ in range(self.chunks_per_leg):
                await ws.send(CHUNK)
            await ws.send(json.dumps({"type": "flushed"}))

        try:
            async for raw in ws:
                frame = json.loads(raw)
                kind = frame.get("type")
                if kind == "start":
                    self.starts.append(frame)
                    if self.error_on_start:
                        await ws.send(json.dumps({"type": "error", **self.error_on_start}))
                        await ws.close(4429)
                        return
                    await ws.send(json.dumps({"type": "started", "connection": "conn_fake"}))
                elif kind == "text":
                    buffer += frame["text"]
                elif kind == "flush":
                    self.legs.append(buffer)
                    buffer = ""
                    if leg is not None:  # legs are sequential, like the real server
                        await leg
                    leg = asyncio.create_task(run_leg())
                elif kind == "cancel":
                    self.cancels += 1
                    buffer = ""
                    if leg is not None:
                        leg.cancel()
                    await ws.send(json.dumps({"type": "cancelled"}))
                elif kind == "end":
                    pending = (leg, buffer)
                    buffer = ""

                    async def finish(pending=pending) -> None:
                        if pending[0] is not None:
                            await pending[0]
                        if pending[1]:  # a final implicit flush, like the real server
                            self.legs.append(pending[1])
                            for _ in range(self.chunks_per_leg):
                                await ws.send(CHUNK)
                        await ws.send(json.dumps({"type": "done"}))
                        await ws.close(1000)

                    leg = asyncio.create_task(finish())  # cancel_turn cancels this too
        except ConnectionClosed:
            pass
        finally:
            if leg is not None and not leg.done():
                leg.cancel()
            self.closed += 1

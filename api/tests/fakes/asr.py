"""Minimal fake Typhoon ASR realtime WebSocket server for health checks."""

from __future__ import annotations

import json

from websockets.asyncio.server import Server, ServerConnection, serve


class FakeAsrServer:
    """Async context manager serving `/v1/realtime` and emitting `session.created`."""

    def __init__(self, *, first_event_type: str = "session.created") -> None:
        self.first_event_type = first_event_type
        self.url = ""
        self._server: Server | None = None

    async def __aenter__(self) -> FakeAsrServer:
        self._server = await serve(self._handler, "127.0.0.1", 0, subprotocols=["realtime"])
        port = self._server.sockets[0].getsockname()[1]
        self.url = f"ws://127.0.0.1:{port}/v1/realtime"
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._server is not None
        self._server.close()
        await self._server.wait_closed()

    async def _handler(self, ws: ServerConnection) -> None:
        await ws.send(json.dumps({"type": self.first_event_type, "session": {"id": "sess_fake"}}))
        await ws.wait_closed()

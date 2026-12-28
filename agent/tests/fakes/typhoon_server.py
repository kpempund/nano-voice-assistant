"""In-process fake of the Typhoon ASR realtime WebSocket server (warit-s/typhoon-asr-streaming)."""

from __future__ import annotations

import base64
import json
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed


class FakeTyphoonServer:
    """Async context manager serving `/v1/realtime` with subprotocol `realtime`.

    Like the real server it does not reset on commit, so tests exercise one connection per
    utterance. Recorded state: `connections`, `session_updates`, `audio_bytes` (bytes appended
    per connection, in connection order).
    """

    def __init__(
        self,
        *,
        final_transcript: str = "",
        interim_every: int = 5,
        busy: bool = False,
        port: int = 0,
        models: list[str] | None = None,
    ) -> None:
        self._port = port
        self.final_transcript = final_transcript
        self.interim_every = interim_every
        self.busy = busy
        self.models = models
        self.connections = 0
        self.session_updates: list[dict[str, Any]] = []
        self.audio_bytes: list[int] = []
        self.appends: list[int] = []
        self.url = ""
        self._server: Server | None = None

    async def __aenter__(self) -> FakeTyphoonServer:
        self._server = await serve(self._handler, "127.0.0.1", self._port, subprotocols=["realtime"])
        port = self._server.sockets[0].getsockname()[1]
        self.url = f"ws://127.0.0.1:{port}/v1/realtime"
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._server is not None
        self._server.close()
        await self._server.wait_closed()

    async def _handler(self, ws: ServerConnection) -> None:
        self.connections += 1
        self.audio_bytes.append(0)
        self.appends.append(0)
        idx = len(self.audio_bytes) - 1
        appends = 0
        deltas = 0
        try:
            session = {"id": "sess_fake"} | ({"models": self.models} if self.models else {})
            await ws.send(json.dumps({"type": "session.created", "session": session}))
            async for raw in ws:
                event = json.loads(raw)
                kind = event.get("type")
                if kind == "session.update":
                    self.session_updates.append(event)
                    await ws.send(json.dumps({"type": "session.updated", "session": event["session"]}))
                elif kind == "input_audio_buffer.append":
                    if self.busy:
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "error",
                                    "error": {
                                        "type": "invalid_request_error",
                                        "code": "server_busy",
                                        "message": "busy",
                                    },
                                }
                            )
                        )
                        continue
                    self.audio_bytes[idx] += len(base64.b64decode(event["audio"]))
                    appends += 1
                    self.appends[idx] = appends
                    if self.final_transcript and appends % self.interim_every == 0:
                        deltas += 1
                        partial = self.final_transcript[: min(len(self.final_transcript), deltas * 3)]
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "conversation.item.input_audio_transcription.delta",
                                    "item_id": "item_1",
                                    "content_index": 0,
                                    "delta": partial[-3:],
                                    "transcript": partial,
                                }
                            )
                        )
                elif kind == "input_audio_buffer.commit":
                    if self.busy:
                        continue
                    await ws.send(json.dumps({"type": "input_audio_buffer.committed", "item_id": "item_1"}))
                    await ws.send(json.dumps({"type": "typhoon.metrics", "metrics": {}}))
                    await ws.send(
                        json.dumps(
                            {
                                "type": "conversation.item.input_audio_transcription.completed",
                                "item_id": "item_1",
                                "content_index": 0,
                                "transcript": self.final_transcript,
                                "usage": {"type": "duration", "seconds": 0.0},
                            }
                        )
                    )
        except ConnectionClosed:
            pass

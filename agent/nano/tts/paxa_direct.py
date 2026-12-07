"""Paxa TTS Flash v2 over its live WebSocket (`WS /v1/tts/live`), as a streaming LiveKit TTS.

S2b measured ~100 ms to first audio here, against ~2.3 s through TokenMe. One WebSocket serves one
reply: LLM text goes through the Thai sentence splitter, and each clause is sent as `text` +
`flush` (one synthesis leg per clause), so the first clause is spoken while the LLM is still
writing. An interrupted reply sends `cancel` and closes the socket, because an open socket holds
one of the account's concurrent slots (the free plan has one).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import websockets
from livekit.agents import (
    DEFAULT_API_CONNECT_OPTIONS,
    APIConnectionError,
    APIConnectOptions,
    APIStatusError,
    APITimeoutError,
    tts,
)
from websockets.asyncio.client import ClientConnection, connect

from nano.tts.thai_tokenizer import ThaiSentenceTokenizer

WS_URL = "wss://api.paxalabs.com/v1/tts/live"
MODEL = "paxa-tts-flash-v2"
VOICE = "kaprao"
SAMPLE_RATE = 24000

_STATUS_BY_CODE = {
    "rate_limited": 429,
    "concurrency_limited": 429,
    "unauthorized": 401,
    "insufficient_credits": 402,
    "key_limit": 403,
    "validation": 400,
    "tag_invalid": 400,
    "provider_unavailable": 503,
}


class PaxaTTS(tts.TTS):
    def __init__(
        self,
        *,
        api_key: str,
        ws_url: str = WS_URL,
        model: str = MODEL,
        voice: str = VOICE,
        sample_rate: int = SAMPLE_RATE,
        on_first_audio: Callable[[int], None] | None = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=True),
            sample_rate=sample_rate,
            num_channels=1,
        )
        self._api_key = api_key
        self._ws_url = ws_url
        self._model = model
        self._voice = voice
        self._on_first_audio = on_first_audio
        self._tokenizer = ThaiSentenceTokenizer()

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "paxa"

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts.ChunkedStream:
        return self._synthesize_with_stream(text, conn_options=conn_options)

    def stream(
        self, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> PaxaSynthesizeStream:
        return PaxaSynthesizeStream(tts=self, conn_options=conn_options)


class PaxaSynthesizeStream(tts.SynthesizeStream):
    def __init__(self, *, tts: PaxaTTS, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, conn_options=conn_options)
        self._paxa = tts

    async def _connect(self) -> ClientConnection:
        p = self._paxa
        try:
            async with asyncio.timeout(self._conn_options.timeout):
                ws = await connect(
                    p._ws_url,
                    additional_headers={"Authorization": f"Bearer {p._api_key}"},
                    max_size=None,
                )
                try:
                    await ws.send(
                        json.dumps(
                            {
                                "type": "start",
                                "model": p._model,
                                "voice": p._voice,
                                "format": "pcm",
                                "sample_rate": p.sample_rate,
                            }
                        )
                    )
                    event = json.loads(await ws.recv())
                    if event.get("type") == "error":
                        raise _status_error(event)
                    if event.get("type") != "started":
                        raise APIConnectionError(f"unexpected Paxa reply: {str(event)[:120]}")
                except BaseException:
                    await ws.close()
                    raise
                return ws
        except TimeoutError as e:
            raise APITimeoutError("timed out connecting to Paxa TTS") from e
        except (OSError, websockets.WebSocketException) as e:
            raise APIConnectionError(f"could not connect to Paxa TTS: {e}") from e

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        request_id = uuid.uuid4().hex
        output_emitter.initialize(
            request_id=request_id,
            sample_rate=self._paxa.sample_rate,
            num_channels=1,
            mime_type="audio/pcm",
            stream=True,
        )
        output_emitter.start_segment(segment_id=request_id)
        ws = await self._connect()  # opened right away: overlaps the LLM's time to first token

        sentences = self._paxa._tokenizer.stream()
        finished = False
        first_flush_at: float | None = None
        first_audio_seen = False

        async def feed() -> None:
            async for item in self._input_ch:
                if isinstance(item, str):
                    sentences.push_text(item)
                else:
                    sentences.flush()
            sentences.end_input()

        async def send() -> None:
            nonlocal first_flush_at
            async for sentence in sentences:
                await ws.send(json.dumps({"type": "text", "text": sentence.token}))
                if first_flush_at is None:
                    first_flush_at = time.perf_counter()
                await ws.send(json.dumps({"type": "flush"}))
            await ws.send(json.dumps({"type": "end"}))

        async def receive() -> None:
            nonlocal finished, first_audio_seen
            async for message in ws:
                if isinstance(message, bytes):
                    if not first_audio_seen and first_flush_at is not None:
                        first_audio_seen = True
                        cb = self._paxa._on_first_audio
                        if cb is not None:
                            cb(round((time.perf_counter() - first_flush_at) * 1000))
                    output_emitter.push(message)
                    continue
                event = json.loads(message)
                kind = event.get("type")
                if kind == "error":
                    raise _status_error(event)
                if kind == "done":
                    finished = True
                    return
            raise APIConnectionError("Paxa TTS closed the connection before `done`")

        tasks = [asyncio.create_task(c(), name=f"paxa-{c.__name__}") for c in (feed, send, receive)]
        try:
            await asyncio.gather(*tasks)
        except websockets.WebSocketException as e:
            raise APIConnectionError(f"Paxa TTS connection failed: {e}") from e
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if not finished:  # interrupted or failed: stop synthesis and free the concurrency slot
                with contextlib.suppress(Exception):
                    async with asyncio.timeout(0.5):
                        await ws.send(json.dumps({"type": "cancel"}))
            with contextlib.suppress(Exception):
                await asyncio.wait_for(ws.close(), timeout=1.0)
            await sentences.aclose()


def _status_error(event: dict[str, Any]) -> APIStatusError:
    err = event.get("error") if isinstance(event.get("error"), dict) else {}
    code = str(event.get("code") or event.get("title") or err.get("code") or "internal")
    message = str(event.get("message") or event.get("detail") or err.get("message") or code)
    status = _STATUS_BY_CODE.get(code, 500)
    # rate_limited is a per-minute budget (retry_after ~15 s): LiveKit's 0.1 s / 2 s retries would
    # only burn more of it. concurrency_limited clears when the in-flight request ends: retry.
    retryable = False if code == "rate_limited" else None
    return APIStatusError(
        f"Paxa TTS {code}: {message}", status_code=status, body=event, retryable=retryable
    )

"""LiveKit STT plugin for the Typhoon ASR streaming server (warit-s/typhoon-asr-streaming).

The upstream server does not reset on `input_audio_buffer.commit`, so every utterance gets its
own WebSocket connection: it is opened on the first audio frame and closed after the flush that
finalizes the utterance.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from typing import Any

import numpy as np
import websockets
from livekit import rtc
from livekit.agents import (
    DEFAULT_API_CONNECT_OPTIONS,
    NOT_GIVEN,
    APIConnectionError,
    APIConnectOptions,
    APIStatusError,
    APITimeoutError,
    NotGivenOr,
    stt,
)
from livekit.agents.language import LanguageCode
from livekit.agents.utils import AudioBuffer
from websockets.asyncio.client import ClientConnection, connect

logger = logging.getLogger("nano.stt.typhoon")
_LANGUAGE = LanguageCode("th")
_SUBPROTOCOL = "realtime"
# The server re-featurizes the whole utterance on every append, so small appends cost it far more
# CPU than the audio is worth and it falls behind real time when the machine is busy.
_BATCH_MS = 200
_APPEND = "input_audio_buffer.append"
_COMMIT = "input_audio_buffer.commit"
_DELTA = "conversation.item.input_audio_transcription.delta"
_COMPLETED = "conversation.item.input_audio_transcription.completed"


class TyphoonSTT(stt.STT):
    def __init__(
        self,
        *,
        ws_url: str,
        latency_ms: int = 480,
        sample_rate: int = 16000,
        commit_timeout: float = 3.0,
    ) -> None:
        super().__init__(
            # manual_flush: the stream finalizes only on flush, so manual turn commits must flush
            capabilities=stt.STTCapabilities(
                streaming=True, interim_results=True, manual_flush=True
            )
        )
        self._ws_url = ws_url
        self._latency_ms = latency_ms
        self._sample_rate = sample_rate
        self._commit_timeout = commit_timeout

    @property
    def model(self) -> str:
        return "typhoon-asr-streaming-115m"

    @property
    def provider(self) -> str:
        return "typhoon"

    async def _open(self, conn_options: APIConnectOptions) -> ClientConnection:
        """Connect, await `session.created`, and send `session.update`."""
        try:
            async with asyncio.timeout(conn_options.timeout):
                ws = await connect(self._ws_url, subprotocols=[_SUBPROTOCOL])
                try:
                    first = json.loads(await ws.recv())
                    if first.get("type") == "error":
                        raise _status_error(first)
                    await ws.send(
                        json.dumps(
                            {
                                "type": "session.update",
                                "session": {
                                    "type": "transcription",
                                    "audio": {
                                        "input": {
                                            "format": {
                                                "type": "audio/pcm",
                                                "rate": self._sample_rate,
                                            }
                                        }
                                    },
                                    "typhoon": {"latency_ms": self._latency_ms},
                                },
                            }
                        )
                    )
                except BaseException:
                    await ws.close()
                    raise
                return ws
        except TimeoutError as e:
            raise APITimeoutError("timed out connecting to Typhoon ASR") from e
        except (OSError, websockets.WebSocketException) as e:
            raise APIConnectionError(f"could not connect to Typhoon ASR: {e}") from e

    async def _recognize_impl(
        self,
        buffer: AudioBuffer,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions,
    ) -> stt.SpeechEvent:
        frame = rtc.combine_audio_frames(buffer)
        converter = _Mono16k(frame.sample_rate, self._sample_rate)
        chunks = [*converter.push(frame), *converter.flush()]

        ws = await self._open(conn_options)
        try:
            for chunk in chunks:
                await ws.send(_append_event(chunk))
            await ws.send(json.dumps({"type": _COMMIT}))
            transcript = await self._wait_completed(ws)
        except (OSError, websockets.WebSocketException) as e:
            raise APIConnectionError(f"Typhoon ASR connection failed: {e}") from e
        finally:
            await ws.close()
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(language=_LANGUAGE, text=transcript)],
        )

    async def _wait_completed(self, ws: ClientConnection) -> str:
        try:
            async with asyncio.timeout(self._commit_timeout):
                async for raw in ws:
                    event = json.loads(raw)
                    if event.get("type") == "error":
                        raise _status_error(event)
                    if event.get("type") == _COMPLETED:
                        return str(event.get("transcript", ""))
        except TimeoutError as e:
            raise APITimeoutError("timed out waiting for the final transcript") from e
        raise APIConnectionError("Typhoon ASR closed the connection before the final transcript")

    def stream(
        self,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> TyphoonRecognizeStream:
        return TyphoonRecognizeStream(stt=self, conn_options=conn_options)


def _empty_final() -> stt.SpeechEvent:
    return stt.SpeechEvent(
        type=stt.SpeechEventType.FINAL_TRANSCRIPT,
        alternatives=[stt.SpeechData(language=_LANGUAGE, text="")],
    )


class TyphoonRecognizeStream(stt.RecognizeStream):
    def __init__(self, *, stt: TyphoonSTT, conn_options: APIConnectOptions) -> None:
        # Resampling is done in `_run`, not by the base class: the base class flushes its
        # resampler on every flush(), which emits stray tail frames after the utterance's own
        # flush sentinel and would open a phantom connection for them.
        super().__init__(stt=stt, conn_options=conn_options)
        self._typhoon = stt
        self._resampler: _Mono16k | None = None

    async def _run(self) -> None:
        ws: ClientConnection | None = None
        reader: asyncio.Task[None] | None = None
        sent_samples = 0
        pending: list[rtc.AudioFrame] = []
        pending_samples = 0
        opened_at = 0.0
        completed: asyncio.Future[str] = asyncio.get_running_loop().create_future()

        async def read_events(conn: ClientConnection) -> None:
            async for raw in conn:
                event = json.loads(raw)
                kind = event.get("type")
                if kind == _DELTA:
                    self._mark_provider_progress()
                    self._event_ch.send_nowait(
                        stt.SpeechEvent(
                            type=stt.SpeechEventType.INTERIM_TRANSCRIPT,
                            alternatives=[
                                stt.SpeechData(
                                    language=_LANGUAGE, text=str(event.get("transcript", ""))
                                )
                            ],
                        )
                    )
                elif kind == _COMPLETED:
                    self._mark_provider_progress()
                    if not completed.done():
                        completed.set_result(str(event.get("transcript", "")))
                elif kind == "error":
                    raise _status_error(event)
                # session.created/updated, input_audio_buffer.committed, typhoon.metrics: ignored

        def raise_if_reader_failed() -> None:
            if reader is not None and reader.done() and not reader.cancelled():
                if exc := reader.exception():
                    raise exc

        async def send_frames(conn: ClientConnection, chunks: list[rtc.AudioFrame]) -> None:
            if chunks:
                try:
                    await conn.send(_append_event(rtc.combine_audio_frames(chunks)))
                except websockets.ConnectionClosed as e:
                    raise_if_reader_failed()
                    raise APIConnectionError(f"Typhoon ASR connection lost: {e}") from e

        async def close_utterance() -> None:
            nonlocal ws, reader, completed
            if reader is not None:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)
            if ws is not None:
                await ws.close()
            ws = reader = None
            completed = asyncio.get_running_loop().create_future()

        try:
            async for item in self._input_ch:
                if isinstance(item, rtc.AudioFrame):
                    if ws is None:
                        opened_at = time.perf_counter()
                        sent_samples = 0
                        pending, pending_samples = [], 0
                        ws = await self._typhoon._open(self._conn_options)
                        self._event_ch.send_nowait(
                            stt.SpeechEvent(type=stt.SpeechEventType.START_OF_SPEECH)
                        )
                        reader = asyncio.create_task(read_events(ws), name="typhoon-stt-reader")
                    raise_if_reader_failed()
                    chunks = self._to_server_rate(item)
                    added = sum(c.samples_per_channel for c in chunks)
                    sent_samples += added
                    pending += chunks
                    pending_samples += added
                    if pending_samples * 1000 >= _BATCH_MS * self._typhoon._sample_rate:
                        await send_frames(ws, pending)
                        pending, pending_samples = [], 0
                    continue

                # flush sentinel
                tail = self._flush_resampler()
                if ws is None or reader is None:
                    # No open utterance (a tap with no audio). Still emit an empty final: LiveKit's
                    # commit_user_turn waits for a FINAL_TRANSCRIPT event and would otherwise block
                    # for the whole transcript_timeout; it ignores an empty transcript afterwards.
                    self._event_ch.send_nowait(_empty_final())
                    continue
                await send_frames(ws, pending + tail)
                pending, pending_samples = [], 0
                try:
                    await ws.send(json.dumps({"type": _COMMIT}))
                except websockets.ConnectionClosed as e:
                    raise_if_reader_failed()
                    raise APIConnectionError(f"Typhoon ASR connection lost: {e}") from e
                commit_at = time.perf_counter()
                logger.debug(
                    "typhoon commit",
                    extra={"audio_ms": round(sent_samples / self._typhoon._sample_rate * 1000),
                           "wall_ms": round((commit_at - opened_at) * 1000)},
                )
                transcript = await self._await_final(reader, completed)
                logger.debug(
                    "typhoon final",
                    extra={"finalize_ms": round((time.perf_counter() - commit_at) * 1000)},
                )
                # always emitted, even when empty: it resolves LiveKit's commit wait (see above)
                self._event_ch.send_nowait(
                    stt.SpeechEvent(
                        type=stt.SpeechEventType.FINAL_TRANSCRIPT,
                        alternatives=[
                            stt.SpeechData(language=_LANGUAGE, text=transcript.strip())
                        ],
                    )
                )
                self._event_ch.send_nowait(stt.SpeechEvent(type=stt.SpeechEventType.END_OF_SPEECH))
                await close_utterance()
        finally:
            await close_utterance()

    def _to_server_rate(self, frame: rtc.AudioFrame) -> list[rtc.AudioFrame]:
        if self._resampler is None or self._resampler.input_rate != frame.sample_rate:
            self._resampler = _Mono16k(frame.sample_rate, self._typhoon._sample_rate)
        return self._resampler.push(frame)

    def _flush_resampler(self) -> list[rtc.AudioFrame]:
        if self._resampler is None:
            return []
        tail = self._resampler.flush()
        self._resampler = None  # a fresh resampler per utterance: no state leaks across flushes
        return tail

    async def _await_final(
        self, reader: asyncio.Task[None], completed: asyncio.Future[str]
    ) -> str:
        done, _ = await asyncio.wait(
            {reader, completed},
            timeout=self._typhoon._commit_timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if completed in done:
            return completed.result()
        if reader in done:
            if not reader.cancelled() and (exc := reader.exception()):
                raise exc
            raise APIConnectionError("Typhoon ASR closed the connection before the final transcript")
        raise APITimeoutError("timed out waiting for the final transcript")


class _Mono16k:
    """Downmix to mono and resample to the server rate; passthrough when already there."""

    def __init__(self, input_rate: int, output_rate: int) -> None:
        self.input_rate = input_rate
        self._resampler = (
            None
            if input_rate == output_rate
            else rtc.AudioResampler(input_rate, output_rate, num_channels=1)
        )

    def push(self, frame: rtc.AudioFrame) -> list[rtc.AudioFrame]:
        frame = _downmix(frame)
        return [frame] if self._resampler is None else self._resampler.push(frame)

    def flush(self) -> list[rtc.AudioFrame]:
        return [] if self._resampler is None else self._resampler.flush()


def _downmix(frame: rtc.AudioFrame) -> rtc.AudioFrame:
    if frame.num_channels == 1:
        return frame
    samples = np.frombuffer(frame.data, dtype=np.int16).reshape(-1, frame.num_channels)
    mono = samples.astype(np.int32).mean(axis=1).astype(np.int16)
    return rtc.AudioFrame(mono.tobytes(), frame.sample_rate, 1, len(mono))


def _append_event(frame: rtc.AudioFrame) -> str:
    return json.dumps(
        {"type": _APPEND, "audio": base64.b64encode(bytes(frame.data)).decode("ascii")}
    )


def _status_error(event: dict[str, Any]) -> APIStatusError:
    err = event.get("error") or {}
    message = err.get("message") or err.get("code") or "Typhoon ASR error"
    return APIStatusError(str(message), status_code=-1, body=event)

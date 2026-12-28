"""The local Wayu TTS server (services/wayu-tts), as a LiveKit TTS.

The server turns one piece of text into audio in one go, so this is not a streaming TTS: wrap it in
`tts.StreamAdapter` with the Thai sentence splitter to speak a reply clause by clause.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable

import aiohttp
from livekit.agents import (
    DEFAULT_API_CONNECT_OPTIONS,
    APIConnectionError,
    APIConnectOptions,
    APIStatusError,
    APITimeoutError,
    tts,
)

MODEL = "wayu-paxa-tts-edge"
VOICE = "f_young_warm"
SAMPLE_RATE = 24000


class WayuTTS(tts.TTS):
    def __init__(
        self,
        *,
        url: str,
        voice: str = VOICE,
        on_first_audio: Callable[[int], None] | None = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=SAMPLE_RATE,
            num_channels=1,
        )
        self._url = url.rstrip("/")
        self._voice = voice
        self._on_first_audio = on_first_audio

    @property
    def model(self) -> str:
        return MODEL

    @property
    def provider(self) -> str:
        return "wayu"

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts.ChunkedStream:
        return _WayuStream(tts=self, input_text=text, conn_options=conn_options)


class _WayuStream(tts.ChunkedStream):
    def __init__(self, *, tts: WayuTTS, input_text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._wayu = tts

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        started = time.perf_counter()
        timeout = aiohttp.ClientTimeout(total=self._conn_options.timeout)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                url = f"{self._wayu._url}/v1/tts"
                async with session.post(url, json={"text": self.input_text, "voice": self._wayu._voice}) as reply:
                    if reply.status != 200:
                        raise APIStatusError(
                            f"Wayu TTS HTTP {reply.status}", status_code=reply.status, body=None
                        )
                    audio = await reply.read()
        except TimeoutError as e:
            raise APITimeoutError("timed out waiting for Wayu TTS") from e
        except aiohttp.ClientError as e:
            raise APIConnectionError(f"could not reach Wayu TTS: {e}") from e

        if self._wayu._on_first_audio is not None:
            self._wayu._on_first_audio(round((time.perf_counter() - started) * 1000))
        output_emitter.initialize(
            request_id=uuid.uuid4().hex,
            sample_rate=self._wayu.sample_rate,
            num_channels=1,
            mime_type="audio/pcm",
        )
        output_emitter.push(audio)

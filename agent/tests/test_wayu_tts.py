import asyncio
import json

import numpy as np
import pytest
from aiohttp import web
from livekit.agents import APIConnectionError, APIConnectOptions, APIStatusError

from nano.tts.wayu import WayuTTS

NO_RETRY = APIConnectOptions(max_retry=0, timeout=2.0)
PCM = np.arange(4800, dtype="<i2").tobytes()  # 0.2 s at 24 kHz


class FakeWayu:
    def __init__(self, status: int = 200) -> None:
        self.status, self.texts, self.bodies = status, [], []

    async def __aenter__(self) -> "FakeWayu":
        app = web.Application()
        app.router.add_post("/v1/tts", self._speak)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.url = f"http://127.0.0.1:{self._runner.addresses[0][1]}"
        return self

    async def __aexit__(self, *exc) -> None:
        await self._runner.cleanup()

    async def _speak(self, request: web.Request) -> web.Response:
        self.bodies.append(json.loads(await request.read()))
        self.texts.append(self.bodies[-1]["text"])
        if self.status != 200:
            return web.Response(status=self.status, text="boom")
        return web.Response(body=PCM, content_type="audio/pcm")


async def synth(tts: WayuTTS, text: str) -> bytes:
    async with asyncio.timeout(10):
        async with tts.synthesize(text, conn_options=NO_RETRY) as stream:
            return b"".join([bytes(ev.frame.data) async for ev in stream])


async def test_speaks_the_text_and_passes_the_audio_through():
    seen: list[int] = []
    async with FakeWayu() as server:
        tts = WayuTTS(url=server.url + "/", on_first_audio=seen.append)
        assert await synth(tts, "สวัสดีครับ") == PCM
        await tts.aclose()
    assert server.texts == ["สวัสดีครับ"]
    assert len(seen) == 1 and seen[0] >= 0


async def test_the_request_names_the_voice():
    async with FakeWayu() as server:
        tts = WayuTTS(url=server.url, voice="m_mid_warm")
        await synth(tts, "สวัสดีครับ")
        await tts.aclose()
    assert server.bodies == [{"text": "สวัสดีครับ", "voice": "m_mid_warm"}]


async def test_server_error_is_a_status_error():
    async with FakeWayu(status=500) as server:
        tts = WayuTTS(url=server.url)
        with pytest.raises(APIStatusError) as e:
            await synth(tts, "สวัสดีครับ")
        assert e.value.status_code == 500
        await tts.aclose()


async def test_server_down_is_a_connection_error():
    async with FakeWayu() as server:
        url = server.url
    tts = WayuTTS(url=url)
    with pytest.raises(APIConnectionError):
        await synth(tts, "สวัสดีครับ")
    await tts.aclose()


def test_shape():
    tts = WayuTTS(url="http://x")
    assert tts.sample_rate == 24000 and tts.num_channels == 1 and not tts.capabilities.streaming
    assert tts.provider == "wayu" and tts.model == "wayu-paxa-tts-edge"

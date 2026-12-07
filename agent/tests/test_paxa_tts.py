import asyncio

import pytest
from livekit.agents import APIConnectOptions, APIStatusError

from nano.tts.paxa_direct import PaxaTTS
from tests.fakes.paxa_server import CHUNK, FakePaxaServer

NO_RETRY = APIConnectOptions(max_retry=0, timeout=2.0)


def make(server: FakePaxaServer, **kw) -> PaxaTTS:
    return PaxaTTS(api_key="pxa_test", ws_url=server.url, **kw)


async def synth(tts: PaxaTTS, tokens: list[str]):
    stream = tts.stream(conn_options=NO_RETRY)
    frames = []
    try:
        for t in tokens:
            stream.push_text(t)
        stream.end_input()
        async with asyncio.timeout(10):
            async for ev in stream:
                frames.append(ev)
    finally:
        await stream.aclose()
    return frames


async def test_streams_audio_and_closes_the_connection():
    async with FakePaxaServer() as srv:
        frames = await synth(make(srv), ["ได้ครับ ขอเช็คปฏิทินให้สักครู่ครับ"])
        samples = sum(f.frame.samples_per_channel for f in frames)
        assert samples > 0 and frames[-1].is_final
        assert frames[0].frame.sample_rate == 24000 and frames[0].frame.num_channels == 1
        await asyncio.sleep(0.1)
        assert srv.connections == 1 and srv.closed == 1  # frees the free tier's single slot


async def test_start_frame_and_auth_header():
    async with FakePaxaServer() as srv:
        await synth(make(srv), ["สวัสดีครับ"])
        start = srv.starts[0]
        assert start["model"] == "paxa-tts-flash-v2" and start["voice"] == "kaprao"
        assert start["format"] == "pcm" and start["sample_rate"] == 24000
        assert srv.headers[0]["authorization"] == "Bearer pxa_test"


async def test_thai_clauses_become_separate_legs_in_order():
    async with FakePaxaServer() as srv:
        text = "ได้ครับ เดี๋ยวผมเช็คปฏิทินให้สักครู่ครับ แล้วจะแจ้งผลให้ทราบทันทีครับ"
        frames = await synth(make(srv), [text[:10], text[10:30], text[30:]])
        assert len(srv.legs) >= 2, srv.legs
        assert "".join(srv.legs).replace(" ", "") == text.replace(" ", "")
        assert sum(f.frame.samples_per_channel for f in frames) >= 2400 * len(srv.legs)


async def test_audio_is_pcm16_unchanged():
    async with FakePaxaServer(chunks_per_leg=1) as srv:
        frames = await synth(make(srv), ["ได้ครับ"])
        data = b"".join(bytes(f.frame.data) for f in frames)
        assert data == CHUNK * len(srv.legs)


async def test_rate_limited_account_raises_status_error():
    err = {"code": "concurrency_limited", "message": "wait for an in-flight request"}
    async with FakePaxaServer(error_on_start=err) as srv:
        with pytest.raises(APIStatusError) as e:
            await synth(make(srv), ["สวัสดีครับ"])
        assert e.value.status_code == 429


async def test_per_minute_rate_limit_is_not_retried():
    err = {"code": "rate_limited", "message": "slow down", "retry_after": 15}
    async with FakePaxaServer(error_on_start=err) as srv:
        with pytest.raises(APIStatusError) as e:
            await synth(make(srv), ["สวัสดีครับ"])
        assert e.value.status_code == 429 and e.value.retryable is False


async def test_concurrency_limit_stays_retryable():
    err = {"code": "concurrency_limited", "message": "wait for an in-flight request"}
    async with FakePaxaServer(error_on_start=err) as srv:
        with pytest.raises(APIStatusError) as e:
            await synth(make(srv), ["สวัสดีครับ"])
        assert e.value.retryable is True


async def test_interrupt_cancels_and_releases_the_slot():
    async with FakePaxaServer(leg_delay=5.0) as srv:
        tts = make(srv)
        stream = tts.stream(conn_options=NO_RETRY)
        stream.push_text("ได้ครับ ขอเช็คปฏิทินให้สักครู่ครับ")
        stream.end_input()
        await asyncio.sleep(0.5)  # a leg is being synthesized
        await stream.aclose()  # barge-in
        await asyncio.sleep(0.2)
        assert srv.cancels == 1 and srv.closed == 1


def test_capabilities():
    tts = PaxaTTS(api_key="k")
    assert tts.capabilities.streaming and tts.sample_rate == 24000 and tts.num_channels == 1
    assert tts.model == "paxa-tts-flash-v2" and tts.provider == "paxa"


def test_make_tts_builds_paxa_from_settings():
    from nano.config import load_settings
    from nano.providers.paxa import make_tts

    t = make_tts(load_settings({"OPENAI_API_KEY": "o", "PAXA_API_KEY": "pxa_x"}))
    assert isinstance(t, PaxaTTS) and t._api_key == "pxa_x" and t._voice == "kaprao"


async def test_on_first_audio_called_once_with_ms():
    seen: list[int] = []
    async with FakePaxaServer() as srv:
        await synth(make(srv, on_first_audio=seen.append), ["ได้ครับ ขอเช็คปฏิทินให้สักครู่ครับ แล้วจะแจ้งผลให้ทราบครับ"])
    assert len(seen) == 1 and isinstance(seen[0], int) and seen[0] >= 0

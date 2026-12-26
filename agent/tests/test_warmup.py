import asyncio
import socket
import time

from nano.warmup import warm_asr
from tests.fakes.typhoon_server import FakeTyphoonServer


async def test_warm_asr_ok():
    async with FakeTyphoonServer() as srv:
        ok, detail = await warm_asr(srv.url)
        assert (ok, detail) == (True, "ready")
        # a full silent round trip: audio was sent (~0.5 s of PCM16 @ 16 kHz) and committed
        assert srv.audio_bytes == [16000]
        assert srv.session_updates


async def test_warm_asr_busy_server_is_not_ready():
    async with FakeTyphoonServer(busy=True) as srv:  # a busy server errors instead of answering
        ok, detail = await warm_asr(srv.url, ready_timeout_s=1)
        assert ok is False and detail


async def test_warm_asr_closed_port_fails_fast():
    t0 = time.monotonic()
    ok, detail = await warm_asr("ws://127.0.0.1:9/v1/realtime", open_timeout_s=1)
    assert ok is False and detail
    assert time.monotonic() - t0 < 2


async def test_warm_asr_waits_for_a_server_that_is_still_loading():
    """The ASR container opens its port only once the model is loaded."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    warming = asyncio.create_task(
        warm_asr(f"ws://127.0.0.1:{port}/v1/realtime", open_timeout_s=10, retry_delay_s=0.05)
    )
    await asyncio.sleep(0.3)
    assert not warming.done()
    async with FakeTyphoonServer(port=port):
        assert await warming == (True, "ready")

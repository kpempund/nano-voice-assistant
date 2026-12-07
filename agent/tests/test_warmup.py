import time

from nano.warmup import warm_asr
from tests.fakes.typhoon_server import FakeTyphoonServer


async def test_warm_asr_ok():
    async with FakeTyphoonServer() as srv:
        ok, detail = await warm_asr(srv.url)
        assert ok is True and isinstance(detail, str)


async def test_warm_asr_closed_port_fails_fast():
    t0 = time.monotonic()
    ok, detail = await warm_asr("ws://127.0.0.1:9/v1/realtime", open_timeout_s=1)
    assert ok is False and detail
    assert time.monotonic() - t0 < 2

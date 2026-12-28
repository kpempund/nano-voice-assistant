import asyncio
import socket
import time

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from nano_api.app import create_app
from nano_api.health import check_agent, check_asr, check_livekit, gather_health
from tests.fakes.asr import FakeAsrServer


def _unused_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_gather_health_runs_concurrently():
    async def slow_ok():
        await asyncio.sleep(0.5)
        return True, "ok"

    t0 = time.monotonic()
    res = await gather_health({"a": slow_ok, "b": slow_ok, "c": slow_ok}, timeout_s=2.0)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0
    assert res == {
        "components": {
            "a": {"ok": True, "detail": "ok"},
            "b": {"ok": True, "detail": "ok"},
            "c": {"ok": True, "detail": "ok"},
        }
    }


async def test_health_components_fail_fast():
    async def hang():
        await asyncio.sleep(5.0)
        return True, "never"

    async def fast():
        return True, "ok"

    t0 = time.monotonic()
    res = await gather_health({"slow": hang, "fast": fast}, timeout_s=2.0)
    elapsed = time.monotonic() - t0
    assert elapsed < 2.5
    assert res["components"]["slow"] == {"ok": False, "detail": "timeout"}
    assert res["components"]["fast"] == {"ok": True, "detail": "ok"}


async def test_check_livekit(serve_app):
    def build_ok():
        app = FastAPI()

        @app.get("/")
        def root():
            return Response("OK", media_type="text/plain")

        @app.get("/worker")
        def worker():
            return {"worker_type": "JT_ROOM", "active_jobs": 0}

        return app

    def build_other():
        app = FastAPI()

        @app.get("/{path:path}")
        def page(path: str):
            return Response("a dev server that answers everything", media_type="text/html")

        return app

    def build_err():
        app = FastAPI()

        @app.get("/")
        def root():
            return Response("ERR", status_code=500)

        return app

    ok_url = serve_app(build_ok).removesuffix("/mcp") + "/"
    err_url = serve_app(build_err).removesuffix("/mcp") + "/"

    assert (await check_livekit(ok_url))[0] is True
    assert (await check_livekit(err_url))[0] is False
    assert (await check_agent(ok_url))[0] is True
    assert (await check_agent(err_url))[0] is False
    other_url = serve_app(build_other).removesuffix("/mcp") + "/"
    assert await check_agent(other_url) == (False, "another program answers on this port")


async def test_check_asr():
    async with FakeAsrServer() as server:
        assert await check_asr(server.url) == (True, "reachable")

    port = _unused_port()
    ok, _ = await check_asr(f"ws://127.0.0.1:{port}/v1/realtime")
    assert ok is False


def test_health_route_shape(settings):
    app = create_app(settings)

    async def ok():
        return True, "ok"

    async def down():
        return False, "not signed in"

    app.state.health_checks = {
        "livekit": ok,
        "agent": ok,
        "asr": ok,
        "google": down,
    }
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"components"}
    assert set(body["components"].keys()) == {"livekit", "agent", "asr", "google"}
    assert body["components"]["google"] == {"ok": False, "detail": "not signed in"}


def test_health_does_not_wait_for_a_slow_google(settings, hanging_server):
    from dataclasses import replace

    app = create_app(replace(settings, workspace_mcp_url=f"http://127.0.0.1:{hanging_server}/mcp"))
    t0 = time.monotonic()
    body = TestClient(app).get("/health").json()
    assert time.monotonic() - t0 < 2.8
    google = body["components"]["google"]
    assert google["ok"] is False
    assert google["detail"] == "warming"


def test_the_local_voice_counts_only_while_it_is_used(settings):
    from dataclasses import replace

    app = create_app(replace(settings, wayu_url=f"http://127.0.0.1:{_unused_port()}"))
    client = TestClient(app)
    assert "voice" not in client.get("/health").json()["components"]
    client.put("/settings", json={"tts_provider": "wayu"})
    assert client.get("/health").json()["components"]["voice"]["ok"] is False

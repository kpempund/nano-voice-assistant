from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import nano_api.system as system
from nano_api.app import create_app
from nano_api.system import SystemMonitor, parse_cpu, parse_gpu, parse_ram
from nano_api.upcoming import parse_events, upcoming_events
from tests.fakes import workspace_mcp as fake

EVENTS = """Successfully retrieved 4 events from calendar 'primary' for user@example.com:
- "Team "A" sync" (Starts: 2026-12-18T10:00:00+07:00 [Asia/Bangkok; weekday: Friday], Ends: 2026-12-18T11:00:00+07:00 [Asia/Bangkok]) ID: ev1 | Link: https://x
- "Old standup" (Starts: 2026-12-18T12:00:00+07:00, Ends: 2026-12-18T12:15:00+07:00) Status: cancelled ID: ev2 | Link: https://x
- "Holiday" (Starts: 2026-12-19 [Asia/Bangkok], Ends: 2026-12-20 [Asia/Bangkok]) ID: ev3 | Link: https://x
- "Review" (Starts: 2026-12-21T14:00:00+07:00, Ends: 2026-12-21T15:00:00+07:00) Meeting: https://m ID: ev4 | Link: https://x
- "Later" (Starts: 2026-12-22T14:00:00+07:00, Ends: 2026-12-22T15:00:00+07:00) ID: ev5 | Link: https://x"""
STAT = "cpu  100 0 50 800 50 0 0 0 0 0\ncpu0 1 1 1 1\n"
MEMINFO = "MemTotal:       16777216 kB\nMemFree:         1000 kB\nMemAvailable:    8388608 kB\n"


@pytest.fixture
def workspace(serve_app, monkeypatch):
    monkeypatch.setattr(fake, "EVENTS_TEXT", EVENTS)
    return serve_app(fake.build_app)


def test_parsers():
    assert parse_cpu(STAT) == (150, 1000)
    assert parse_ram(MEMINFO) == {"used_gb": 8.0, "total_gb": 16.0}
    assert parse_gpu("12, 2046, 6141\n") == {"pct": 12, "vram_used_gb": 2.0, "vram_total_gb": 6.0}


async def test_cpu_is_the_load_between_two_reads(tmp_path, monkeypatch):
    async def no_gpu():
        return None

    monkeypatch.setattr(system, "_read_gpu", no_gpu)
    monkeypatch.setattr(system, "CACHE_TTL_S", 0.0)
    (tmp_path / "meminfo").write_text(MEMINFO)
    (tmp_path / "stat").write_text(STAT)
    monitor = SystemMonitor(tmp_path)
    assert (await monitor.read())["cpu_pct"] == 0  # nothing moved yet
    (tmp_path / "stat").write_text("cpu  130 0 60 860 50 0 0 0 0 0\n")  # 40 busy of 100
    reading = await monitor.read()
    assert reading["cpu_pct"] == 40
    assert reading["ram"] == {"used_gb": 8.0, "total_gb": 16.0}
    assert reading["gpu"] is None


async def test_unreadable_machine_gives_none(tmp_path, monkeypatch):
    monkeypatch.setattr(system, "_GPU_QUERY", ("no-such-binary-nano",))
    reading = await SystemMonitor(tmp_path).read()
    assert (reading["cpu_pct"], reading["ram"], reading["gpu"]) == (None, None, None)
    assert reading["uptime_s"] >= 0


async def test_host_stats_replace_the_docker_vm_numbers(tmp_path, serve_app):
    (tmp_path / "stat").write_text(STAT)
    (tmp_path / "meminfo").write_text(MEMINFO)
    host = {"cpu_pct": 45, "ram": {"used_gb": 21.1, "total_gb": 24.0}}

    def build():
        app = FastAPI()
        app.get("/")(lambda: host)
        return app

    url = serve_app(build).removesuffix("/mcp") + "/"
    reading = await SystemMonitor(tmp_path, host_stats_url=url).read()
    assert {k: reading[k] for k in host} == host
    # Not running: no numbers, never the VM's.
    reading = await SystemMonitor(tmp_path, host_stats_url="http://127.0.0.1:1/").read()
    assert (reading["cpu_pct"], reading["ram"]) == (None, None)


def test_system_route(settings):
    body = TestClient(create_app(settings)).get("/system").json()
    assert set(body) == {"cpu_pct", "ram", "gpu", "uptime_s"}


def test_parse_events_skips_cancelled():
    assert [e["title"] for e in parse_events(EVENTS)] == ['Team "A" sync', "Holiday", "Review", "Later"]
    assert parse_events(EVENTS)[1]["start"] == "2026-12-19"


async def test_upcoming_returns_the_next_three(workspace):
    res = await upcoming_events(workspace, "user@example.com", now=datetime(2026, 12, 18, tzinfo=UTC))
    assert res["status"] == "ok"
    assert [e["id"] for e in res["items"]] == ["ev1", "ev3", "ev4"]


async def test_upcoming_without_google(serve_app, monkeypatch, hanging_server):
    assert (await upcoming_events("http://127.0.0.1:1/mcp", None))["status"] == "signed_out"
    monkeypatch.setattr(fake, "EVENTS_TEXT", "**ACTION REQUIRED: Google Authentication Needed**")
    url = serve_app(fake.build_app)
    assert (await upcoming_events(url, "user@example.com"))["status"] == "signed_out"
    hang = f"http://127.0.0.1:{hanging_server}/mcp"
    res = await upcoming_events(hang, "user@example.com", timeout_s=0.5)
    assert res == {"status": "unavailable", "items": []}


def test_upcoming_route_signed_out(client):
    assert client.get("/calendar/upcoming").json() == {"status": "signed_out", "items": []}

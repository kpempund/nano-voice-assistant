import asyncio
import socket
import time
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from nano_api.app import create_app
from nano_api import google
from nano_api.google import GoogleConnection
from tests.fakes import workspace_mcp as fake_mcp


def _unused_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _make_client(settings, url: str) -> TestClient:
    return TestClient(create_app(replace(settings, workspace_mcp_url=url)))


def test_status_connected(settings, serve_app, monkeypatch):
    monkeypatch.setattr(fake_mcp, "AUTHORIZED", True)
    creds = Path(settings.google_creds_dir)
    creds.mkdir(parents=True)
    (creds / "user@example.com.json").write_text("{}", encoding="utf-8")

    url = serve_app(fake_mcp.build_app)
    client = _make_client(settings, url)
    resp = client.get("/connections/google")
    assert resp.status_code == 200
    assert resp.json() == {
        "connected": True,
        "email": "user@example.com",
        "consent_url": None,
        "detail": "ok",
    }


def test_status_needs_auth(settings, serve_app, monkeypatch):
    monkeypatch.setattr(fake_mcp, "AUTHORIZED", False)
    url = serve_app(fake_mcp.build_app)
    client = _make_client(settings, url)
    resp = client.get("/connections/google")
    assert resp.status_code == 200
    body = resp.json()
    assert body["connected"] is False
    assert body["consent_url"] is not None
    assert body["consent_url"].startswith("https://accounts.google.com/")
    assert body["detail"] == "not signed in"


def test_status_needs_auth_with_credential_file(settings, serve_app, monkeypatch):
    monkeypatch.setattr(fake_mcp, "AUTHORIZED", False)
    creds = Path(settings.google_creds_dir)
    creds.mkdir(parents=True)
    (creds / "user@example.com.json").write_text("{}", encoding="utf-8")
    client = _make_client(settings, serve_app(fake_mcp.build_app))
    body = client.get("/connections/google").json()
    assert body["connected"] is False
    assert body["email"] == "user@example.com"
    assert body["detail"] == "authorization required"
    assert body["consent_url"].startswith("https://accounts.google.com/")


async def test_status_cached_30s(tmp_path, serve_app, monkeypatch):
    monkeypatch.setattr(fake_mcp, "AUTHORIZED", True)
    fake_mcp.CALLS.clear()
    creds = tmp_path / "creds"
    creds.mkdir()
    (creds / "user@example.com.json").write_text("{}", encoding="utf-8")

    now = 100.0
    conn = GoogleConnection(
        mcp_url=serve_app(fake_mcp.build_app),
        creds_dir=creds,
        clock=lambda: now,
    )
    first = await conn.status()
    assert first.connected is True
    assert len(fake_mcp.CALLS) == 1

    now = 120.0  # within 30s
    second = await conn.status()
    assert second == first
    assert len(fake_mcp.CALLS) == 1

    third = await conn.status(refresh=True)
    assert third.connected is True
    assert len(fake_mcp.CALLS) == 2

    now = 155.0  # past 30s from refresh
    await conn.status()
    assert len(fake_mcp.CALLS) == 3


def test_status_when_mcp_down(settings):
    port = _unused_port()
    client = _make_client(settings, f"http://127.0.0.1:{port}/mcp")
    t0 = time.monotonic()
    resp = client.get("/connections/google")
    elapsed = time.monotonic() - t0
    assert elapsed < 2.5
    assert resp.status_code == 200
    body = resp.json()
    assert body["connected"] is False
    assert body["detail"].startswith("workspace-mcp unreachable")


def test_disconnect_deletes_credentials(settings, serve_app, monkeypatch):
    monkeypatch.setattr(fake_mcp, "AUTHORIZED", True)
    creds = Path(settings.google_creds_dir)
    creds.mkdir(parents=True)
    cred_file = creds / "user@example.com.json"
    cred_file.write_text("{}", encoding="utf-8")
    (creds / "oauth_states.json").write_text("{}", encoding="utf-8")
    (creds / "other.json").write_text("{}", encoding="utf-8")

    url = serve_app(fake_mcp.build_app)
    client = _make_client(settings, url)
    assert client.get("/connections/google").json()["connected"] is True

    resp = client.delete("/connections/google")
    assert resp.status_code == 200
    body = resp.json()
    assert body["connected"] is False
    assert body["email"] is None
    assert "note" in body and body["note"]
    assert not cred_file.exists()
    assert (creds / "oauth_states.json").exists()
    assert (creds / "other.json").exists()


def test_disconnect_is_idempotent(settings, serve_app):
    url = serve_app(fake_mcp.build_app)
    client = _make_client(settings, url)
    r1 = client.delete("/connections/google")
    r2 = client.delete("/connections/google")
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json() == r2.json()
    assert r2.json()["connected"] is False


def test_ignores_oauth_states_json_in_creds_dir(settings, serve_app, monkeypatch):
    monkeypatch.setattr(fake_mcp, "AUTHORIZED", False)
    creds = Path(settings.google_creds_dir)
    creds.mkdir(parents=True)
    (creds / "oauth_states.json").write_text('{"state": "pending"}', encoding="utf-8")

    url = serve_app(fake_mcp.build_app)
    client = _make_client(settings, url)
    resp = client.get("/connections/google")
    assert resp.status_code == 200
    body = resp.json()
    assert body["connected"] is False
    assert body["email"] is None
    assert body["consent_url"] is not None


async def test_tool_error_without_auth_marker_is_not_connected(tmp_path, monkeypatch):
    from nano_api import google as google_mod

    creds = tmp_path / "creds"
    creds.mkdir()
    (creds / "user@example.com.json").write_text("{}", encoding="utf-8")

    async def fake_call(*args, **kwargs):
        return "Some tool validation error", True

    monkeypatch.setattr(google_mod, "call_tool_text", fake_call)
    conn = GoogleConnection(mcp_url="http://127.0.0.1:1/mcp", creds_dir=creds)
    st = await conn.status()
    assert st.connected is False
    assert st.email == "user@example.com"
    assert st.detail == "Some tool validation error"


async def test_status_hanging_mcp_is_unreachable(tmp_path, hanging_server, monkeypatch):
    monkeypatch.setattr(google, "PROBE_TIMEOUT_S", 0.5)
    conn = GoogleConnection(mcp_url=f"http://127.0.0.1:{hanging_server}/mcp", creds_dir=tmp_path)
    t0 = time.monotonic()
    st = await conn.status()
    assert time.monotonic() - t0 < 2.5
    assert st.connected is False
    assert st.detail.startswith("workspace-mcp unreachable")


def _slow_google(monkeypatch, answers):
    """Each call waits for its event, then returns or raises its answer."""
    calls = []

    async def call(*args, **kwargs):
        wait, answer = answers[len(calls)]
        calls.append(1)
        await wait.wait()
        if isinstance(answer, Exception):
            raise answer
        return answer, False

    monkeypatch.setattr(google, "call_tool_text", call)
    return calls


async def test_a_slow_first_answer_is_waited_for_and_not_asked_again(tmp_path, monkeypatch):
    (tmp_path / "user@example.com.json").write_text("{}", encoding="utf-8")
    go = asyncio.Event()
    calls = _slow_google(monkeypatch, [(go, "calendars")])
    conn = GoogleConnection(mcp_url="http://x/mcp", creds_dir=tmp_path)

    assert (await conn.status(timeout_s=0.01)).detail == "warming"
    page = asyncio.create_task(conn.status())
    await asyncio.sleep(0.01)
    go.set()
    assert (await page).connected is True
    assert (await conn.status(timeout_s=0.01)).connected is True
    assert len(calls) == 1


async def test_an_unreachable_server_is_asked_again_soon(tmp_path, monkeypatch):
    (tmp_path / "user@example.com.json").write_text("{}", encoding="utf-8")
    now, go, wait = 100.0, asyncio.Event(), asyncio.Event()
    go.set()
    calls = _slow_google(monkeypatch, [(go, google.ProbeError("refused")), (wait, "calendars")])
    conn = GoogleConnection(mcp_url="http://x/mcp", creds_dir=tmp_path, clock=lambda: now)

    assert (await conn.status()).detail == "workspace-mcp unreachable: refused"
    await conn.status()
    assert len(calls) == 1
    now = 104.0
    # Still asking: the last answer stands, so the page does not flicker.
    assert (await conn.status(timeout_s=0.01)).detail == "workspace-mcp unreachable: refused"
    wait.set()
    assert (await conn.status()).connected is True
    assert len(calls) == 2


async def test_disconnecting_drops_an_answer_that_is_on_its_way(tmp_path, monkeypatch):
    (tmp_path / "user@example.com.json").write_text("{}", encoding="utf-8")
    go = asyncio.Event()
    _slow_google(monkeypatch, [(go, "calendars")])
    conn = GoogleConnection(mcp_url="http://x/mcp", creds_dir=tmp_path)
    await conn.status(timeout_s=0.01)

    conn.disconnect()
    go.set()
    await asyncio.sleep(0.01)
    assert conn._cached_status is None

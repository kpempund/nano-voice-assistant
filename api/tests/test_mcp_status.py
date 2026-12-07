import socket
from pathlib import Path

from nano_api.mcp_status import load_servers, server_status
from tests.fakes import workspace_mcp as fake_mcp

REPO_MCP_CONFIG = Path(__file__).resolve().parents[2] / "agent" / "config" / "mcp_servers.yaml"


def _unused_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_load_servers_from_repo_config():
    servers = load_servers(REPO_MCP_CONFIG, env={})
    assert len(servers) == 1
    assert servers[0]["name"] == "google"
    assert servers[0]["url"] == "http://127.0.0.1:8001/mcp"
    assert len(servers[0]["allowed"]) == 10


async def test_server_status_reports_missing(serve_app):
    url = serve_app(fake_mcp.build_app)
    res = await server_status(
        {
            "name": "google",
            "url": url,
            "allowed": ["get_events", "search_contacts", "send_gmail_message"],
        }
    )
    assert res["name"] == "google"
    assert res["url"] == url
    assert res["ok"] is False
    assert res["tools_allowed"] == 3
    assert res["tools_available"] == 2
    assert res["missing"] == ["send_gmail_message"]
    assert res["last_error"] is None


async def test_server_status_down():
    port = _unused_port()
    res = await server_status(
        {
            "name": "google",
            "url": f"http://127.0.0.1:{port}/mcp",
            "allowed": ["get_events", "search_contacts"],
        }
    )
    assert res["ok"] is False
    assert res["tools_allowed"] == 2
    assert res["tools_available"] == 0
    assert res["missing"] == ["get_events", "search_contacts"]
    assert res["last_error"]


def test_connections_mcp_route(client, settings, tmp_path, serve_app):
    url = serve_app(fake_mcp.build_app)
    cfg = tmp_path / "mcp.yaml"
    cfg.write_text(
        f"""
servers:
  google:
    url: {url}
    allowed_tools:
      calendar: [get_events]
      contacts: [search_contacts]
""".strip(),
        encoding="utf-8",
    )
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from nano_api.app import create_app

    c = TestClient(create_app(replace(settings, mcp_config_path=str(cfg))))
    resp = c.get("/connections/mcp")
    assert resp.status_code == 200
    assert resp.json() == {
        "servers": [
            {
                "name": "google",
                "url": url,
                "ok": True,
                "tools_allowed": 2,
                "tools_available": 2,
                "missing": [],
                "last_error": None,
            }
        ]
    }


async def test_server_status_hanging_is_not_ok_fast(hanging_server):
    import time

    t0 = time.monotonic()
    res = await server_status(
        {"name": "x", "url": f"http://127.0.0.1:{hanging_server}/mcp", "allowed": ["a"]}
    )
    assert time.monotonic() - t0 < 2.5
    assert res["ok"] is False

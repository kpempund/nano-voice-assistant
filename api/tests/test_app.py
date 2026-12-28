from nano_api.config import load_api_settings


def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_cors_allows_web_origin_only(client):
    ok = client.options(
        "/healthz",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"

    bad = client.options(
        "/healthz",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in bad.headers


def test_cors_allows_the_desktop_app(client):
    r = client.options("/healthz", headers={
        "Origin": "http://tauri.localhost", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://tauri.localhost"


def test_settings_from_env():
    s = load_api_settings({"LIVEKIT_PUBLIC_URL": "ws://x:1", "SESSIONS_DIR": "/s"})
    assert s.livekit_public_url == "ws://x:1"
    assert s.sessions_dir == "/s"
    assert s.livekit_api_key == "devkey"
    assert s.web_origin == "http://localhost:5173"

    s2 = load_api_settings({"NANO_DB_PATH": "/tmp/custom.db"})
    assert s2.db_path == "/tmp/custom.db"

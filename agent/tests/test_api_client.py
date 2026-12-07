import json
import socket
import time

from nano.api_client import fetch_display_name


def _unused_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _make_settings_app(payload: dict):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def build_app():
        async def app(scope, receive, send):
            if scope["type"] != "http":
                return
            status = 200 if scope["path"] == "/settings" else 404
            await send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [(b"content-type", b"application/json")],
                }
            )
            await send({"type": "http.response.body", "body": body if status == 200 else b"{}"})

        return app

    return build_app


async def test_display_name_from_api(serve_app):
    base_url = serve_app(_make_settings_app({"display_name": "ต้น", "ptt_key": "Ctrl+Space"})).removesuffix("/mcp")
    name = await fetch_display_name(base_url, "Fallback")
    assert name == "ต้น"


async def test_empty_name_uses_fallback(serve_app):
    base_url = serve_app(_make_settings_app({"display_name": "", "ptt_key": "Ctrl+Space"})).removesuffix("/mcp")
    name = await fetch_display_name(base_url, "Fallback")
    assert name == "Fallback"


async def test_display_name_falls_back_when_api_down():
    port = _unused_port()
    t0 = time.monotonic()
    name = await fetch_display_name(f"http://127.0.0.1:{port}", "Fallback", timeout_s=1.0)
    assert time.monotonic() - t0 < 1.5
    assert name == "Fallback"


async def test_display_name_falls_back_when_api_hangs(hanging_server):
    t0 = time.monotonic()
    name = await fetch_display_name(f"http://127.0.0.1:{hanging_server}", "Fallback")
    assert time.monotonic() - t0 < 1.5
    assert name == "Fallback"

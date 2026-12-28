import json
import socket
import time
from dataclasses import replace

import pytest

from nano.api_client import (
    SettingsUnavailable,
    UserSettings,
    fetch_user_settings,
    refresh_user_settings,
)


FALLBACK = UserSettings(display_name="Fallback", claude_model="kept")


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
    user = await fetch_user_settings(base_url, FALLBACK)
    assert user == replace(FALLBACK, display_name="ต้น")


async def test_empty_name_uses_fallback(serve_app):
    base_url = serve_app(_make_settings_app({"display_name": "", "ptt_key": "Ctrl+Space"})).removesuffix("/mcp")
    user = await fetch_user_settings(base_url, FALLBACK)
    assert user == FALLBACK


async def test_display_name_falls_back_when_api_down():
    port = _unused_port()
    t0 = time.monotonic()
    user = await fetch_user_settings(f"http://127.0.0.1:{port}", FALLBACK, timeout_s=1.0)
    assert time.monotonic() - t0 < 1.5
    assert user == FALLBACK


async def test_display_name_falls_back_when_api_hangs(hanging_server):
    t0 = time.monotonic()
    user = await fetch_user_settings(f"http://127.0.0.1:{hanging_server}", FALLBACK)
    assert time.monotonic() - t0 < 1.5
    assert user == FALLBACK


async def test_llm_choice_from_api(serve_app):
    base_url = serve_app(_make_settings_app(
        {"llm_provider": "claude_code", "claude_model": "claude-opus-5-6", "openai_model": 5,
         "efforts": {"claude-opus-5-6": "high"}}
    )).removesuffix("/mcp")
    user = await fetch_user_settings(base_url, FALLBACK)
    assert (user.llm_provider, user.claude_model) == ("claude_code", "claude-opus-5-6")
    assert (user.model, user.effort) == ("claude-opus-5-6", "high")
    assert replace(user, claude_model="claude-haiku-5-5").effort == "low"
    assert user.openai_model == FALLBACK.openai_model  # a bad value is ignored


async def test_particle_comes_from_the_settings(serve_app):
    base_url = serve_app(_make_settings_app({"particle": "ค่ะ"})).removesuffix("/mcp")
    assert (await fetch_user_settings(base_url, FALLBACK)).particle == "ค่ะ"
    assert FALLBACK.particle == "ครับ"


async def test_speech_recognizer_comes_from_the_settings(serve_app):
    payload = {"stt_provider": "poopeyasr", "stt_boost": ["ภูมิ", "spotify"]}
    base_url = serve_app(_make_settings_app(payload)).removesuffix("/mcp")
    user = await fetch_user_settings(base_url, FALLBACK)
    assert user.stt_provider == "poopeyasr" and user.stt_boost == ("ภูมิ", "spotify")


async def test_boost_words_that_are_not_a_list_keep_the_fallback(serve_app):
    base_url = serve_app(_make_settings_app({"stt_boost": "ภูมิ"})).removesuffix("/mcp")
    user = await fetch_user_settings(base_url, replace(FALLBACK, stt_boost=("เดิม",)))
    assert user.stt_boost == ("เดิม",)


async def test_refreshing_reads_the_saved_settings_and_lets_the_name_be_cleared(serve_app):
    base_url = serve_app(_make_settings_app({"display_name": "", "particle": "ค่ะ"})).removesuffix("/mcp")
    user = await refresh_user_settings(base_url, FALLBACK, default_name="", strict=True)
    assert user.display_name == "" and user.particle == "ค่ะ" and user.claude_model == "kept"


async def test_a_strict_refresh_fails_instead_of_keeping_the_old_settings():
    url = f"http://127.0.0.1:{_unused_port()}"
    with pytest.raises(SettingsUnavailable):
        await refresh_user_settings(url, FALLBACK, default_name="", strict=True)
    assert await refresh_user_settings(url, FALLBACK, default_name="", strict=False) == FALLBACK


async def test_voices_from_api(serve_app):
    payload = {"paxa_voice": "nomyen", "wayu_voice": "m_mid_warm"}
    base_url = serve_app(_make_settings_app(payload)).removesuffix("/mcp")
    user = await fetch_user_settings(base_url, FALLBACK)
    assert user == replace(FALLBACK, paxa_voice="nomyen", wayu_voice="m_mid_warm")

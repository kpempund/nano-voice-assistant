import pytest

from nano.config import ConfigError, load_settings


def test_load_settings_reads_env_with_defaults():
    s = load_settings({"TOKENME_API_KEY": "k", "OPENAI_API_KEY": "o"})
    assert s.tokenme_api_key == "k"
    assert s.openai_api_key == "o"
    assert s.tokenme_base_url == "https://api.tokenme.limited/api/v1"
    assert s.user_agent == "nano-voice-assistant/0.1.0"
    assert s.asr_ws_url == "ws://localhost:8000/v1/realtime"
    assert s.asr_latency_ms == 1040
    assert (s.livekit_url, s.livekit_api_key, s.livekit_api_secret) == (
        "ws://localhost:7880",
        "devkey",
        "secret",
    )


def test_env_overrides_defaults():
    s = load_settings(
        {"TOKENME_API_KEY": "k", "OPENAI_API_KEY": "o", "ASR_WS_URL": "ws://asr:8000/v1/realtime", "ASR_LATENCY_MS": "80"}
    )
    assert s.asr_ws_url == "ws://asr:8000/v1/realtime" and s.asr_latency_ms == 80


def test_missing_tokenme_key_raises():
    with pytest.raises(ConfigError, match="TOKENME_API_KEY"):
        load_settings({})


def test_missing_openai_key_raises():
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        load_settings({"TOKENME_API_KEY": "k"})

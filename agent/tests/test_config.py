import pytest

from nano.config import ConfigError, load_settings


def test_load_settings_reads_env_with_defaults():
    s = load_settings({"OPENAI_API_KEY": "o", "PAXA_API_KEY": "p"})
    assert s.paxa_api_key == "p"
    assert s.tokenme_api_key == ""  # TokenMe is optional now (fallback only)
    assert s.openai_api_key == "o"
    assert s.tokenme_base_url == "https://api.tokenme.limited/api/v1"
    assert s.user_agent == "nano-voice-assistant/0.1.0"
    assert s.asr_ws_url == "ws://localhost:8000/v1/realtime"
    assert (s.livekit_url, s.livekit_api_key, s.livekit_api_secret) == (
        "ws://localhost:7880",
        "devkey",
        "secret",
    )


def test_env_overrides_defaults():
    s = load_settings(
        {"OPENAI_API_KEY": "o", "PAXA_API_KEY": "p", "ASR_WS_URL": "ws://asr:8000/v1/realtime"}
    )
    assert s.asr_ws_url == "ws://asr:8000/v1/realtime"


def test_missing_openai_key_raises():
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        load_settings({"PAXA_API_KEY": "p"})


def test_missing_paxa_key_raises():
    with pytest.raises(ConfigError, match="PAXA_API_KEY"):
        load_settings({"OPENAI_API_KEY": "o"})


def test_tokenme_key_is_read_when_present():
    assert load_settings({"OPENAI_API_KEY": "o", "PAXA_API_KEY": "p", "TOKENME_API_KEY": "t"}).tokenme_api_key == "t"


def test_v1_defaults():
    s = load_settings({"OPENAI_API_KEY": "o", "PAXA_API_KEY": "p"})
    assert s.workspace_mcp_url == "http://127.0.0.1:8001/mcp"
    assert s.sessions_dir.replace("\\", "/").endswith("data/sessions")
    assert s.user_display_name == ""


def test_v1_overrides():
    s = load_settings({"OPENAI_API_KEY": "o", "PAXA_API_KEY": "p",
                       "WORKSPACE_MCP_URL": "http://127.0.0.1:9/mcp", "SESSIONS_DIR": "/tmp/s", "USER_DISPLAY_NAME": "ต้น"})
    assert (s.workspace_mcp_url, s.sessions_dir, s.user_display_name) == ("http://127.0.0.1:9/mcp", "/tmp/s", "ต้น")


def test_api_url_setting():
    default = load_settings({"OPENAI_API_KEY": "o", "PAXA_API_KEY": "p"})
    assert default.api_url == "http://127.0.0.1:8080"

    overridden = load_settings({"OPENAI_API_KEY": "o", "PAXA_API_KEY": "p", "API_URL": "http://api:8080"})
    assert overridden.api_url == "http://api:8080"


def test_pc_control_settings_and_hidden_token():
    env = {"OPENAI_API_KEY": "k", "PAXA_API_KEY": "p"}
    assert load_settings(env).nano_pc_token == ""
    assert load_settings(env).nano_pc_url == "http://127.0.0.1:8091/mcp"
    s = load_settings({**env, "NANO_PC_TOKEN": " s3cret ", "NANO_PC_URL": "http://pc:1/mcp"})
    assert (s.nano_pc_token, s.nano_pc_url) == ("s3cret", "http://pc:1/mcp")
    assert "s3cret" not in repr(s)

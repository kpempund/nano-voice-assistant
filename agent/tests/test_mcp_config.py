import pytest

from nano.config import ConfigError
from nano.mcp.config import DEFAULT_CONFIG_PATH, load_mcp_config


def _write(tmp_path, body: str):
    p = tmp_path / "mcp.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def _yaml(tools="[a, b]", writes="[a]", cards="{b: emails}"):
    return f"""
servers:
  s:
    url: http://127.0.0.1:1/mcp
    allowed_tools:
      mail: {tools}
    write_tools: {writes}
    result_max_chars: {{mail: 100}}
    ui_cards: {cards}
"""


def test_loads_repo_config():
    [server] = load_mcp_config(DEFAULT_CONFIG_PATH, env={})
    assert server.name == "google"
    assert server.url == "http://127.0.0.1:8001/mcp"
    assert len(server.tools) == 10
    assert server.tools["manage_event"] == "calendar"
    assert server.write_tools == {"manage_event", "draft_gmail_message", "send_gmail_message"}
    assert server.max_chars("search_contacts") == 600
    assert server.ui_cards == {"get_events": "events", "search_gmail_messages": "emails"}


def test_url_env_substitution():
    [server] = load_mcp_config(
        DEFAULT_CONFIG_PATH, env={"WORKSPACE_MCP_URL": "http://127.0.0.1:9/mcp"}
    )
    assert server.url == "http://127.0.0.1:9/mcp"


def test_valid_minimal_config(tmp_path):
    [server] = load_mcp_config(_write(tmp_path, _yaml()), env={})
    assert server.max_chars("a") == 100


def test_write_tool_must_be_allowed(tmp_path):
    with pytest.raises(ConfigError, match="write"):
        load_mcp_config(_write(tmp_path, _yaml(writes="[zzz]")), env={})


def test_too_many_tools_is_an_error(tmp_path):
    tools = "[" + ", ".join(f"t{i}" for i in range(13)) + "]"
    with pytest.raises(ConfigError, match="12"):
        load_mcp_config(_write(tmp_path, _yaml(tools=tools, writes="[]", cards="{}")), env={})


def test_card_tool_must_be_allowed(tmp_path):
    with pytest.raises(ConfigError, match="ui_cards"):
        load_mcp_config(_write(tmp_path, _yaml(cards="{zzz: events}")), env={})

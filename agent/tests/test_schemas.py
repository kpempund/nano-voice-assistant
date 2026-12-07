import json
from pathlib import Path

import pytest

from nano.mcp.schemas import KEPT_PARAMS, MAX_DESCRIPTION_CHARS, call_args, model_schema

_FIXTURE = Path(__file__).resolve().parents[2] / "docs" / "spikes" / "S1b-workspace-mcp-tools.json"
TOOLS = {t["name"]: t for t in json.loads(_FIXTURE.read_text(encoding="utf-8"))}


def _schema(name):
    t = TOOLS[name]
    return model_schema(name, t["description"], t["input_schema"])


@pytest.mark.parametrize("name", sorted(KEPT_PARAMS))
def test_hides_user_google_email(name):
    params = _schema(name)["parameters"]
    assert "user_google_email" not in params["properties"]
    assert "user_google_email" not in params["required"]


def test_manage_event_is_trimmed():
    params = _schema("manage_event")["parameters"]
    assert set(params["properties"]) == set(KEPT_PARAMS["manage_event"])
    assert len(params["properties"]) == 8
    assert params["properties"]["action"]["enum"] == ["create", "update", "delete"]
    assert params["required"] == ["action"]


@pytest.mark.parametrize("name", sorted(KEPT_PARAMS))
def test_description_is_bounded(name):
    assert len(_schema(name)["description"]) <= MAX_DESCRIPTION_CHARS


@pytest.mark.parametrize("name", sorted(KEPT_PARAMS))
def test_required_only_lists_kept_params(name):
    params = _schema(name)["parameters"]
    assert set(params["required"]) <= set(params["properties"])
    assert params["type"] == "object"


def test_call_args_adds_fixed_and_drops_unknown():
    out = call_args("search_gmail_messages", {"query": "in:inbox", "send_updates": "all"})
    assert out == {"query": "in:inbox", "include_headers": True}


def test_call_args_drops_none_and_fixed_wins():
    out = call_args(
        "search_gmail_messages",
        {"query": "x", "page_size": None, "include_headers": False},
    )
    assert out == {"query": "x", "include_headers": True}

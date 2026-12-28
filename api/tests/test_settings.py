import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from nano_api.app import create_app
from nano_api.settings_store import DEFAULTS


def test_defaults(client):
    resp = client.get("/settings")
    assert resp.status_code == 200
    assert resp.json() == DEFAULTS


def test_partial_update_persists(client, settings):
    resp = client.put("/settings", json={"display_name": "ต้น"})
    assert resp.status_code == 200
    expected = {**DEFAULTS, "display_name": "ต้น"}
    assert resp.json() == expected

    # A brand new client pointing at the same SQLite db still returns the updated value.
    fresh = TestClient(create_app(settings))
    assert fresh.get("/settings").json() == expected


def test_rejects_unknown_key(client):
    resp = client.put("/settings", json={"theme": "light"})
    assert resp.status_code == 422


def test_rejects_wrong_types_and_lengths(client):
    client.put("/settings", json={"ptt_key": "Space", "display_name": "Nano"})
    before = client.get("/settings").json()

    for bad in [
        {"latency_overlay": "yes"},
        {"latency_overlay": 1},
        {"ptt_key": ""},
        {"ptt_key": "x" * 33},
        {"ptt_key": 123},
        {"ptt_key": None},
        {"display_name": "x" * 41},
        {"display_name": False},
        {"display_name": None},
        {"latency_overlay": None},
    ]:
        resp = client.put("/settings", json=bad)
        assert resp.status_code == 422, f"Expected 422 for {bad!r}, got {resp.status_code}"

    assert client.get("/settings").json() == before


def test_thai_round_trip(client):
    thai_name = "สมชาย ใจดี"
    resp = client.put("/settings", json={"display_name": thai_name})
    assert resp.status_code == 200
    assert resp.json()["display_name"] == thai_name
    assert client.get("/settings").json()["display_name"] == thai_name


def test_llm_choice_persists(client, settings):
    choice = {"llm_provider": "claude_code", "claude_model": "claude-sonnet-5-6"}
    resp = client.put("/settings", json=choice)
    assert resp.status_code == 200
    assert TestClient(create_app(settings)).get("/settings").json() == {**DEFAULTS, **choice}


def test_rejects_unknown_llm_choice(client):
    for bad in [
        {"llm_provider": "gemini"},
        {"openai_model": "claude-haiku-5-5"},
        {"claude_model": "gpt-6-luna"},
        {"claude_model": None},
    ]:
        assert client.put("/settings", json=bad).status_code == 422, bad
    assert client.get("/settings").json() == DEFAULTS


def test_stored_model_no_longer_offered_reads_as_default(client, settings):
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        conn.execute("INSERT INTO settings VALUES('claude_model', '\"claude-old\"')")
    assert client.get("/settings").json() == DEFAULTS


def test_effort_is_remembered_per_model(client):
    client.put("/settings", json={"efforts": {"claude-haiku-5-5": "high"}})
    resp = client.put("/settings", json={"efforts": {"gpt-6-luna": "none"}})
    assert resp.json()["efforts"] == {
        **DEFAULTS["efforts"], "claude-haiku-5-5": "high", "gpt-6-luna": "none"
    }


def test_rejects_unsupported_effort(client):
    for bad in [
        {"claude-haiku-5-5": "none"},
        {"gpt-6-luna": "minimal"},
        {"unknown-model": "low"},
        {"gpt-6-luna": 3},
        "high",
        None,
    ]:
        assert client.put("/settings", json={"efforts": bad}).status_code == 422, bad
    assert client.get("/settings").json() == DEFAULTS


def test_tts_choice_persists(client, settings):
    assert client.get("/settings").json()["tts_provider"] == "paxa"
    assert client.put("/settings", json={"tts_provider": "wayu"}).status_code == 200
    assert TestClient(create_app(settings)).get("/settings").json()["tts_provider"] == "wayu"
    for bad in ("piper", "", None, 1):
        assert client.put("/settings", json={"tts_provider": bad}).status_code == 422, bad


def test_particle_choice_persists(client, settings):
    assert client.get("/settings").json()["particle"] == "ครับ"
    assert client.put("/settings", json={"particle": "ค่ะ"}).status_code == 200
    assert TestClient(create_app(settings)).get("/settings").json()["particle"] == "ค่ะ"
    for bad in ("คะ", "", None):
        assert client.put("/settings", json={"particle": bad}).status_code == 422, bad


def test_speech_recognition_settings(client):
    assert client.get("/settings").json()["stt_provider"] == "typhoon"
    resp = client.put("/settings", json={"stt_provider": "poopeyasr", "stt_boost": ["ภูมิ", "spotify"]})
    assert resp.json()["stt_provider"] == "poopeyasr"
    assert resp.json()["stt_boost"] == ["ภูมิ", "spotify"]


@pytest.mark.parametrize(
    "bad",
    [
        {"stt_provider": "whisper"},
        {"stt_boost": "ภูมิ"},
        {"stt_boost": [""]},
        {"stt_boost": [" "]},
        {"stt_boost": ["x" * 51]},
        {"stt_boost": ["a"] * 51},
        {"stt_boost": [1]},
        {"stt_boost": None},
    ],
)
def test_bad_speech_recognition_settings_are_refused(client, bad):
    assert client.put("/settings", json=bad).status_code == 422


def test_voice_choice_persists_per_engine(client, settings):
    before = client.get("/settings").json()
    assert (before["paxa_voice"], before["wayu_voice"]) == ("kaprao", "f_young_warm")
    assert client.put("/settings", json={"paxa_voice": "nomyen", "wayu_voice": "m_mid_warm"}).status_code == 200
    after = TestClient(create_app(settings)).get("/settings").json()
    assert (after["paxa_voice"], after["wayu_voice"]) == ("nomyen", "m_mid_warm")


@pytest.mark.parametrize(
    "bad",
    [
        {"paxa_voice": "f_young_warm"},  # a voice of the other engine
        {"wayu_voice": "kaprao"},
        {"paxa_voice": ""},
        {"paxa_voice": None},
    ],
)
def test_bad_voices_are_refused(client, bad):
    assert client.put("/settings", json=bad).status_code == 422
    assert client.get("/settings").json() == DEFAULTS


def test_a_stored_voice_no_longer_offered_reads_as_default(client, settings):
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        conn.execute("INSERT INTO settings VALUES('paxa_voice', '\"gone\"')")
    assert client.get("/settings").json() == DEFAULTS


def test_voice_lists_are_complete():
    from nano_api.voices import PAXA_VOICES, WAYU_VOICES

    assert [list(PAXA_VOICES.values()).count(g) for g in "fm"] == [26, 24]
    assert len(WAYU_VOICES) == 12
    assert all(gender == voice[0] for voice, gender in WAYU_VOICES.items())

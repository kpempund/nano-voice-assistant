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

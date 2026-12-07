import json
import shutil
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "sessions"


@pytest.fixture
def seeded_sessions(settings):
    shutil.copytree(FIXTURES_DIR, Path(settings.sessions_dir))
    return Path(settings.sessions_dir)


def test_list_newest_first(client, seeded_sessions):
    resp = client.get("/sessions")
    assert resp.status_code == 200
    items = resp.json()["sessions"]
    assert [item["session_id"] for item in items] == ["s-new", "s-old"]
    assert items[0] == {
        "session_id": "s-new",
        "date": "2026-12-07",
        "started_at": "2026-12-07T10:00:00+00:00",
        "ended_at": "2026-12-07T10:01:35+00:00",
        "duration_s": 95,
        "turns": 2,
        "tools": ["get_events", "search_contacts"],
    }
    assert items[1]["duration_s"] is None
    assert items[1]["ended_at"] is None
    assert items[1]["tools"] == []


def test_limit(client, seeded_sessions):
    resp = client.get("/sessions?limit=1")
    assert resp.status_code == 200
    assert [item["session_id"] for item in resp.json()["sessions"]] == ["s-new"]

    assert client.get("/sessions?limit=0").status_code == 422
    assert client.get("/sessions?limit=201").status_code == 422


def test_detail_returns_stored_json(client, seeded_sessions):
    resp = client.get("/sessions/s-new")
    assert resp.status_code == 200
    expected = json.loads((FIXTURES_DIR / "2026-12-07" / "s-new.json").read_text(encoding="utf-8"))
    assert resp.json() == expected


def test_unknown_id_404(client, seeded_sessions):
    resp = client.get("/sessions/does-not-exist")
    assert resp.status_code == 404


def test_rejects_traversal_ids(client, seeded_sessions, tmp_path):
    (tmp_path / "outside.json").write_text(
        '{"v": 1, "session_id": "outside", "started_at": "2026-12-07T00:00:00Z", "turns": []}',
        encoding="utf-8",
    )
    for bad in [
        "..%2F..%2Fsecrets",
        "%2E%2E",
        "a.b",
        "x" * 65,
        "..%2Foutside",
    ]:
        resp = client.get(f"/sessions/{bad}")
        assert resp.status_code in (404, 422), f"Unexpected {resp.status_code} for {bad!r}"


def test_list_skips_broken_files(client, seeded_sessions):
    (seeded_sessions / "2026-12-07" / "bad.json").write_text('{"v":1,', encoding="utf-8")
    resp = client.get("/sessions")
    assert resp.status_code == 200
    assert [item["session_id"] for item in resp.json()["sessions"]] == ["s-new", "s-old"]


def test_detail_of_broken_file_is_409(client, seeded_sessions):
    (seeded_sessions / "2026-12-07" / "bad.json").write_text('{"v":1,', encoding="utf-8")
    resp = client.get("/sessions/bad")
    assert resp.status_code == 409
    assert resp.json() == {"detail": "unreadable session"}


def test_missing_dir_is_empty(client):
    resp = client.get("/sessions")
    assert resp.status_code == 200
    assert resp.json() == {"sessions": []}


def _write_session(root, name, *, started="2026-12-07T09:00:00+00:00", ended=None, tool_calls=None):
    turn = {"user": "hi", "assistant": "yo"}
    if tool_calls is not None:
        turn["tool_calls"] = tool_calls
    doc = {"v": 1, "session_id": name, "started_at": started, "ended_at": ended, "turns": [turn]}
    (root / "2026-12-07" / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_hand_edited_sessions_do_not_break_list(client, seeded_sessions):
    _write_session(seeded_sessions, "naive-end", ended="2026-12-07T09:05:00")
    _write_session(seeded_sessions, "bad-tc", tool_calls=5)
    _write_session(seeded_sessions, "mixed", started="2026-12-07T09:00:00", ended="2026-12-07T09:05:00+00:00")
    resp = client.get("/sessions")
    assert resp.status_code == 200
    assert [i["session_id"] for i in resp.json()["sessions"]] == ["s-new", "s-old"]
    for bad in ("naive-end", "bad-tc", "mixed"):
        r = client.get(f"/sessions/{bad}")
        assert r.status_code == 409, bad
        assert r.json() == {"detail": "unreadable session"}


def test_null_tool_calls_is_fine(client, seeded_sessions):
    _write_session(seeded_sessions, "null-tc", tool_calls=None)
    assert client.get("/sessions/null-tc").status_code == 200

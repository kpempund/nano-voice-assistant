import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timezone

import pytest

from nano.gate import PendingAction, State
from nano.session_log import SessionLog

CONFIG = {"llm": "gpt-6-luna", "tts_voice": "kaprao", "stt": "typhoon"}
NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)


def make(tmp_path, **kw):
    return SessionLog(tmp_path, config=CONFIG, session_id="s1", now=lambda: NOW, **kw)


def read(log):
    return json.loads(log.path.read_text(encoding="utf-8"))


def action(state=State.PENDING, decided_by=None):
    return PendingAction(id="a1", server="s", tool="send_gmail_message", args={}, summary_th="x",
                         details={}, created_at=0.0, expires_at=60.0, state=state,
                         decided_by=decided_by)


def test_file_layout_and_header(tmp_path):
    log = make(tmp_path)
    assert log.path == tmp_path / "2026-12-07" / "s1.json"
    data = read(log)
    assert data["v"] == 1 and data["user_id"] == "me" and data["config"] == CONFIG
    assert data["session_id"] == "s1"
    assert data["started_at"] == NOW.isoformat()
    assert data["turns"] == []


def test_generated_session_id(tmp_path):
    log = SessionLog(tmp_path, config=CONFIG, now=lambda: NOW)
    assert log.session_id and log.path.name == f"{log.session_id}.json"


def test_turn_tool_pending_agent_latency(tmp_path):
    log = make(tmp_path)
    assert log.start_turn("สวัสดี", interims=7, cancelled=False) == 0
    log.add_tool_call(server="google", tool="get_events", args={"a": 1}, result_chars=812, ms=640)
    log.upsert_pending(action(State.DONE, "ui"))
    log.set_agent("ครับ", interrupted=True)
    log.set_latency(asr=410, llm_ttft=520, tts_first=None, total=1260)
    t = read(log)["turns"][0]
    assert t["idx"] == 0
    assert t["user"] == {"final": "สวัสดี", "interims": 7, "cancelled": False}
    assert t["tool_calls"] == [{"server": "google", "tool": "get_events", "args": {"a": 1},
                                "result_chars": 812, "ms": 640}]
    assert t["pending_actions"] == [{"id": "a1", "tool": "send_gmail_message", "state": "DONE",
                                     "decided_by": "ui"}]
    assert t["agent"] == {"text": "ครับ", "interrupted": True}
    assert t["latency_ms"] == {"asr": 410, "llm_ttft": 520, "tts_first": None, "total": 1260}


def test_upsert_pending_updates_in_place(tmp_path):
    log = make(tmp_path)
    log.start_turn("x")
    log.upsert_pending(action(State.PENDING))
    log.upsert_pending(action(State.DONE, "voice"))
    pa = read(log)["turns"][0]["pending_actions"]
    assert len(pa) == 1 and pa[0]["state"] == "DONE" and pa[0]["decided_by"] == "voice"


def test_records_before_any_turn_create_an_implicit_turn(tmp_path):
    log = make(tmp_path)
    log.upsert_pending(action())
    t = read(log)["turns"][0]
    assert t["idx"] == 0 and t["user"]["final"] == ""


def test_written_atomically(tmp_path):
    log = make(tmp_path)
    log.start_turn("a")
    log.set_agent("b", interrupted=False)
    assert read(log)["turns"][0]["agent"]["text"] == "b"
    assert list(tmp_path.rglob("*.tmp")) == []


def test_close_sets_ended_at(tmp_path):
    log = make(tmp_path)
    assert read(log).get("ended_at") is None
    log.close()
    assert read(log)["ended_at"] == NOW.isoformat()


def test_set_config_rewrites_the_log(tmp_path):
    log = make(tmp_path)
    log.set_config({"llm": "other"})
    assert read(log)["config"] == {"llm": "other"}


def test_a_reader_does_not_break_a_write(tmp_path):
    """On Windows a file that is open cannot be replaced; the System page reads these files."""
    log = make(tmp_path)
    reader = log.path.open(encoding="utf-8")
    threading.Timer(0.05, reader.close).start()
    log.start_turn("สวัสดีครับ")
    assert read(log)["turns"][0]["user"]["final"] == "สวัสดีครับ"


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses this")
def test_a_file_that_stays_open_costs_one_write_only(tmp_path):
    log = make(tmp_path)
    with log.path.open(encoding="utf-8"):
        log.start_turn("หนึ่ง")
    log.set_agent("สอง", interrupted=False)
    turn = read(log)["turns"][0]
    assert (turn["user"]["final"], turn["agent"]["text"]) == ("หนึ่ง", "สอง")


def test_thai_text_survives_a_windows_code_page(tmp_path):
    code = ("import sys; from pathlib import Path; from nano.session_log import SessionLog; "
            "SessionLog(Path(sys.argv[1]), config={}, session_id='s1').start_turn('นาโน')")
    subprocess.run([sys.executable, "-c", code, str(tmp_path)], check=True,
                   env={**os.environ, "PYTHONUTF8": "0"})
    [path] = tmp_path.glob("*/s1.json")
    assert json.loads(path.read_text(encoding="utf-8"))["turns"][0]["user"]["final"] == "นาโน"

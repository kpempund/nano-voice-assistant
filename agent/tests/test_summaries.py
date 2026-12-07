import pytest

from nano.gate.summaries import UnsupportedAction, summarize

MAIL = {"to": "boss@example.com", "subject": "เลื่อนประชุม", "body": "..."}


def test_send_summary():
    assert summarize("send_gmail_message", MAIL)[0] == "ส่งอีเมลถึง boss@example.com เรื่อง เลื่อนประชุม"


def test_send_reply_in_thread():
    s = summarize("send_gmail_message", {**MAIL, "thread_id": "t1"})[0]
    assert s == "ส่งอีเมลถึง boss@example.com เรื่อง เลื่อนประชุม (ตอบกลับในเธรดเดิม)"


def test_draft_summary():
    assert summarize("draft_gmail_message", MAIL)[0] == "บันทึกฉบับร่างถึง boss@example.com เรื่อง เลื่อนประชุม"


EVENT = {
    "action": "create",
    "summary": "ประชุมทีม",
    "start_time": "2026-12-14T10:00:00",
    "end_time": "2026-12-14T11:00:00",
}


def test_event_create_with_attendees():
    s = summarize("manage_event", {**EVENT, "attendees": ["a@example.com"]})[0]
    assert s == "สร้างนัด ประชุมทีม 2026-12-14T10:00:00 ถึง 2026-12-14T11:00:00 และส่งคำเชิญถึง a@example.com"


def test_event_create_without_attendees():
    s = summarize("manage_event", EVENT)[0]
    assert s == "สร้างนัด ประชุมทีม 2026-12-14T10:00:00 ถึง 2026-12-14T11:00:00"


def test_event_update():
    assert summarize("manage_event", {"action": "update", "event_id": "e1"})[0] == "แก้ไขนัด e1"
    s = summarize("manage_event", {"action": "update", "summary": "ประชุมทีม", "event_id": "e1",
                                   "start_time": "A", "end_time": "B"})[0]
    assert s == "แก้ไขนัด ประชุมทีม เป็น A ถึง B"


def test_event_delete():
    assert summarize("manage_event", {"action": "delete", "event_id": "e1"})[0] == "ลบนัด e1"
    assert summarize("manage_event", {"action": "delete", "summary": "x", "event_id": "e1"})[0] == "ลบนัด x"


@pytest.mark.parametrize("action", ["move", "rsvp"])
def test_unsupported_actions(action):
    with pytest.raises(UnsupportedAction):
        summarize("manage_event", {"action": action})


def test_unsupported_tool():
    with pytest.raises(UnsupportedAction):
        summarize("search_contacts", {})


def test_details_is_copy():
    args = {**MAIL}
    _, details = summarize("send_gmail_message", args)
    details["to"] = "x"
    assert args["to"] == "boss@example.com"

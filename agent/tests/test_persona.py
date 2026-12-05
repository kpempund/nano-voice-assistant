from datetime import date

from nano.persona import build_instructions


def test_instructions_pin_persona():
    s = build_instructions(date(2026, 12, 7))
    for must in ("นาโน", "ครับ", "Asia/Bangkok", "2026-12-07"):
        assert must in s

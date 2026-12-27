from nano.speech_style import polite
from nano.tools import GOOGLE_UNAVAILABLE_TH
from nano.turns import APOLOGY_TH


def test_male_lines_are_left_as_written():
    assert polite(APOLOGY_TH, "ครับ") == APOLOGY_TH


def test_female_lines_use_female_words():
    assert polite(APOLOGY_TH, "ค่ะ") == "ขออภัยค่ะ ระบบมีปัญหาชั่วคราว ลองพูดใหม่อีกครั้งนะคะ"
    assert polite(GOOGLE_UNAVAILABLE_TH, "ค่ะ") == (
        "ตอนนี้ฉันเชื่อมต่อ Google ไม่ได้ค่ะ ลองเชื่อมต่อใหม่ที่หน้า Connections นะคะ"
    )

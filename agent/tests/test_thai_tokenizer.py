import asyncio

from pythainlp.tokenize import word_tokenize

from nano.tts.thai_tokenizer import ThaiSentenceTokenizer, split_thai_sentences


def texts(s):
    return [t for t, _, _ in split_thai_sentences(s)]


def test_splits_on_spaces_between_thai_clauses():
    assert texts("วันนี้มีประชุมสองนัดครับ นัดแรกสิบโมงครับ นัดที่สองบ่ายสองโมงครับ") == [
        "วันนี้มีประชุมสองนัดครับ",
        "นัดแรกสิบโมงครับ",
        "นัดที่สองบ่ายสองโมงครับ",
    ]


def test_merges_short_fragments_forward():
    assert texts("ได้ครับ ส่งอีเมลเรียบร้อยแล้วครับ") == ["ได้ครับ ส่งอีเมลเรียบร้อยแล้วครับ"]


def test_hard_cap_on_run_on_text():
    text = "ผมตรวจสอบตารางนัดหมายของคุณในสัปดาห์หน้าแล้วพบว่ามีช่วงเวลาว่าง" * 4
    chunks = texts(text)
    assert all(len(c) <= 80 for c in chunks) and "".join(chunks) == text
    bounds, pos = set(), 0
    for w in word_tokenize(text, engine="newmm"):
        pos += len(w)
        bounds.add(pos)
    cut, acc = [], 0
    for c in chunks[:-1]:
        acc += len(c)
        cut.append(acc)
    assert all(b in bounds for b in cut)


def test_keeps_english_and_numbers_intact():
    s = "นัดถัดไปคือ Design review เวลา 14.00 น. ส่งไปที่ boss@example.com แล้วครับ"
    chunks = texts(s)
    for token in ("Design review", "14.00", "boss@example.com"):
        assert any(token in c for c in chunks)


def test_offsets_reproduce_input():
    s = "ได้ครับ ส่งอีเมลเรียบร้อยแล้วครับ นัดถัดไปคือ Design review เวลา 14.00 น. ครับ"
    spans = split_thai_sentences(s)
    assert all(s[a:b].strip() == t for t, a, b in spans)
    assert spans[0][1] == 0 and spans[-1][2] == len(s)


async def test_stream_emits_first_clause_before_end_of_input():
    stream = ThaiSentenceTokenizer().stream()
    stream.push_text("วันนี้มีประชุมสองนัดครับ นัดแรกสิบโมง")
    first = await asyncio.wait_for(stream.__anext__(), timeout=1.0)
    assert first.token == "วันนี้มีประชุมสองนัดครับ"
    stream.end_input()
    await stream.aclose()

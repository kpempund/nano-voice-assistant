"""Sends 30 new sentences once to each of two Wayu servers, in turn, and prints how long they took.

    python compare.py http://127.0.0.1:8002 http://127.0.0.1:8012 [folder for five pairs of WAV files]
"""

import json
import random
import statistics
import sys
import time
import urllib.request
import wave
from pathlib import Path

SENTENCES = [
    "ได้เลยครับ", "ขอเช็กปฏิทินให้สักครู่นะครับ", "พรุ่งนี้คุณมีนัดทั้งหมดสามนัดครับ",
    "นัดแรกเริ่มเก้าโมงครึ่ง ประชุมทีมที่ห้องใหญ่ชั้นสิบสอง", "มีอีเมลใหม่ห้าฉบับ สองฉบับมาจากฝ่ายบุคคล",
    "ฉบับแรกเรื่อง Quarterly report ส่งมาเมื่อเช้านี้ครับ", "อยากให้อ่านรายละเอียดไหมครับ",
    "ผมร่างอีเมลตอบกลับไว้ให้แล้ว ลองดูบนหน้าจอก่อนส่งนะครับ", "เปิด Spotify แล้วเล่นเพลงที่ฟังค้างไว้ให้แล้วครับ",
    "ลดเสียงลงเหลือ 30 เปอร์เซ็นต์แล้วครับ", "วันศุกร์ที่ 15 ช่วงบ่ายยังว่างอยู่ครับ", "จะให้ลงนัดเวลาไหนดีครับ",
    "เรียบร้อยครับ ลงนัดทานข้าวกับคุณแม่วันเสาร์ตอนหกโมงเย็นแล้ว", "ไม่พบอีเมลที่ตรงกับที่ค้นหาครับ",
    "ลองบอกชื่อผู้ส่งหรือช่วงเวลาเพิ่มอีกนิดได้ไหมครับ", "คุณบอสส่งไฟล์ presentation มาเมื่อวานตอนสี่โมงเย็น",
    "ตอนนี้อินเทอร์เน็ตมีปัญหา ผมต่อปฏิทินไม่ได้ครับ", "ขอโทษครับ เมื่อกี้ฟังไม่ชัด พูดอีกครั้งได้ไหมครับ",
    "ยกเลิกให้แล้วครับ", "สัปดาห์หน้ามีวันหยุดหนึ่งวันคือวันพุธครับ", "นัดหมอฟันเลื่อนเป็นวันที่ 7 มกราคม เวลา 10:30 น.",
    "จาก Google Meet ที่ตั้งไว้ มีผู้เข้าร่วมทั้งหมดแปดคน", "ถ้าออกจากบ้านตอนแปดโมงน่าจะไปถึงทันครับ",
    "เปิดโปรแกรมให้แล้วครับ", "อีเมลนี้ยาวพอสมควร สรุปสั้นๆ คือเขาขอเลื่อนส่งงานไปอีกสองวัน", "โอเคครับ เดี๋ยวจัดการให้",
    "ประชุมถัดไปอีกสิบห้านาทีจะเริ่มแล้วนะครับ", "ราคารวมทั้งหมด 1,250 บาทครับ", "มีอะไรให้ช่วยอีกไหมครับ",
    "ฝันดีนะครับ พรุ่งนี้เช้ามีนัดแรกตอนสิบโมง",
]


def ask(url: str, text: str) -> tuple[float, bytes]:
    body = json.dumps({"text": text}).encode()
    request = urllib.request.Request(url + "/v1/tts", body, {"content-type": "application/json"})
    started = time.perf_counter()
    audio = urllib.request.urlopen(request, timeout=60).read()
    return (time.perf_counter() - started) * 1000, audio


def save(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1), out.setsampwidth(2), out.setframerate(24_000)
        out.writeframes(pcm)


def main() -> None:
    servers, folder = sys.argv[1:3], Path(sys.argv[3]) if len(sys.argv) > 3 else None
    times: list[list[float]] = [[], []]
    for number, text in enumerate(SENTENCES):
        clips = []
        for i in (0, 1) if number % 2 else (1, 0):
            ms, pcm = ask(servers[i], text)
            times[i].append(ms)
            clips.append((i, pcm))
        if folder and number % 6 == 3:
            folder.mkdir(parents=True, exist_ok=True)
            random.shuffle(clips)  # so that the name says nothing; key.txt does
            for letter, (i, pcm) in zip("ab", clips):
                save(folder / f"{number:02}{letter}.wav", pcm)
                with (folder / "key.txt").open("a", encoding="utf-8") as key:
                    key.write(f"{number:02}{letter} {servers[i]}\n")
    for url, ms in zip(servers, times):
        ninety = statistics.quantiles(ms, n=10)[-1]
        print(f"{url}: median {statistics.median(ms):.0f} ms, 90 % under {ninety:.0f} ms, first {ms[0]:.0f} ms")


if __name__ == "__main__":
    main()

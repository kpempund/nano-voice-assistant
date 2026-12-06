"""Spike S3 — DeepSeek V4.1 Flash via TokenMe: tool choice, TTFT, thinking.

    uv run python -m spikes.s3_llm
"""

from __future__ import annotations

import asyncio
import statistics
from collections import Counter

from nano.config import load_settings
from nano.providers.tokenme import make_tokenme_client
from spikes.common import now_ms

LLM_MODEL = "deepseek-ai/deepseek-v4.1-flash-1017"  # the S3 baseline; the agent now uses gpt-6-luna


def _tool(name: str, desc: str, *params: str) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": desc,
            "parameters": {
                "type": "object",
                "properties": {p: {"type": "string"} for p in params},
                "required": list(params[:1]),
            },
        },
    }


TOOLS = [
    _tool("list_events", "List calendar events in a time range (RFC3339).", "time_min", "time_max"),
    _tool("search_events", "Search calendar events by free-text query.", "query"),
    _tool("suggest_time", "Find free time slots of a given duration in a range.", "duration_minutes", "time_min", "time_max"),
    _tool("create_event", "Create a calendar event. attendees = comma-separated emails.", "summary", "start", "end", "attendees"),
    _tool("update_event", "Move/modify an existing event by id.", "event_id", "start", "end"),
    _tool("delete_event", "Delete an event by id.", "event_id"),
    _tool("search_threads", "Search Gmail threads with Gmail query syntax.", "query"),
    _tool("get_thread", "Read a Gmail thread by id.", "thread_id"),
    _tool("create_draft", "Create an email draft.", "to", "subject", "body"),
    _tool("reply", "Reply to a Gmail thread.", "thread_id", "body"),
    _tool("send_message", "Send a new email.", "to", "subject", "body"),
    _tool("search_contacts", "Look up a person's email address in Google Contacts by name.", "query"),
]

SYSTEM = (
    "คุณคือ นาโน ผู้ช่วยเสียงผู้ชาย ลงท้ายประโยคสุภาพด้วย ครับ เสมอ "
    "ตอบเป็นภาษาไทยพูดสั้นๆ 1–3 ประโยค ไม่ใช้ markdown ไม่ใช้รายการ เว้นวรรคระหว่างวลี "
    "ข้อความผู้ใช้มาจากระบบรู้จำเสียงภาษาไทย คำภาษาอังกฤษอาจถูกสะกดเป็นอักษรไทย และตัวเลขอาจเป็นคำอ่าน "
    "ห้ามขอให้ผู้ใช้สะกดอีเมล ให้ค้นหารายชื่อแทน "
    "Before emailing or inviting anyone, look them up with search_contacts; never invent addresses. "
    "Writes need the user's confirmation. "
    "Today is 2026-12-07 (Monday), timezone Asia/Bangkok."
)

CASES: list[tuple[str, str | None]] = [
    ("พรุ่งนี้มีประชุมอะไรบ้าง", "list_events"),
    ("วันศุกร์บ่ายช่วยหาเวลาว่างหนึ่งชั่วโมงให้หน่อย", "suggest_time"),
    ("มีอีเมลจากพี่บอสเมื่อวานไหม", "search_threads"),
    ("ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุม", "search_contacts"),
    ("ยกเลิกนัดกินข้าวกับต้นวันพุธ", "search_events"),
    ("สร้างนัดประชุมทีมวันจันทร์สิบโมงถึงสิบเอ็ดโมง", "create_event"),
    ("เลื่อนประชุมสแตนด์อัพพรุ่งนี้เป็นสิบโมงครึ่ง", "search_events"),
    ("อ่านอีเมลล่าสุดจากจีเมลให้ฟังหน่อย", "search_threads"),
    ("ตอบกลับอีเมลของคุณสมชายว่ารับทราบครับ", "search_threads"),
    ("สวัสดีครับนาโน", None),
]

VARIANTS: dict[str, dict | None] = {
    "base": None,
    "thinking_off_a": {"thinking": {"type": "disabled"}},
    "thinking_off_b": {"chat_template_kwargs": {"thinking": False}},
}


async def run_once(client, utterance: str, extra_body: dict | None):
    t0 = now_ms()
    ttft = None
    first_tool = None
    reasoning = False
    text = []
    stream = await client.chat.completions.create(
        model=LLM_MODEL,
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": utterance}],
        tools=TOOLS,
        stream=True,
        extra_body=extra_body,
    )
    async for chunk in stream:
        if not chunk.choices:
            continue
        d = chunk.choices[0].delta
        if getattr(d, "reasoning_content", None) or (d.model_extra or {}).get("reasoning_content"):
            reasoning = True
        if d.content or d.tool_calls:
            if ttft is None:
                ttft = now_ms() - t0
        if d.content:
            text.append(d.content)
        if d.tool_calls and first_tool is None:
            for tc in d.tool_calls:
                if tc.function and tc.function.name:
                    first_tool = tc.function.name
                    break
    return ttft or (now_ms() - t0), first_tool, reasoning, "".join(text)


async def main() -> None:
    client = make_tokenme_client(load_settings())
    await run_once(client, "สวัสดี", None)  # warm-up
    for vname, eb in VARIANTS.items():
        ttfts, correct, reasoning_seen, errors = [], 0, False, None
        details = []
        greet_reply = ""
        for utt, expected in CASES:
            picks = []
            for _ in range(3):
                try:
                    ttft, tool, reasoning, text = await run_once(client, utt, eb)
                except Exception as e:  # noqa: BLE001
                    errors = f"{type(e).__name__}: {str(e)[:120]}"
                    break
                ttfts.append(ttft)
                picks.append(tool)
                reasoning_seen |= reasoning
                if expected is None:
                    greet_reply = text
            if errors:
                break
            majority = Counter(picks).most_common(1)[0][0]
            ok = majority == expected
            correct += ok
            details.append((utt, expected, majority, picks, ok))
        print(f"\n### variant `{vname}` extra_body={eb}")
        if errors:
            print(f"unsupported — {errors}")
            continue
        print(f"accuracy {correct}/10 · median TTFT {statistics.median(ttfts):.0f} ms · p90 {sorted(ttfts)[int(len(ttfts)*0.9)-1]:.0f} ms · reasoning seen: {'y' if reasoning_seen else 'n'}")
        print("| utterance | expected | majority | runs | ok |\n|---|---|---|---|---|")
        for utt, exp, maj, picks, ok in details:
            print(f"| {utt} | {exp} | {maj} | {picks} | {'✓' if ok else '✗'} |")
        print(f"no-tool reply: {greet_reply!r}")


if __name__ == "__main__":
    asyncio.run(main())

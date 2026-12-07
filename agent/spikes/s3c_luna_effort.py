"""Spike S3c — gpt-6-luna: reasoning effort (none/low) x spoken filler before tool calls.

Uses the Responses API for every combination (the chat endpoint rejects tools with effort != none).
Per combination: 10 cases x RUNS for step 1 (user utterance -> first text / tool call) and, on the
first run of each tool case, step 2 (fake tool result -> spoken answer).

    uv run python -m spikes.s3c_luna_effort
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
from collections import Counter

from dotenv import load_dotenv
from openai import AsyncOpenAI

from spikes.common import now_ms
from spikes.s3_llm import CASES, SYSTEM, TOOLS

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
MODEL = "gpt-6-luna"
RUNS = 3
PRICE_IN, PRICE_CACHED, PRICE_OUT = 0.10, 0.01, 0.50  # USD per 1M tokens (third-party trackers)

FILLER = (
    " Before calling any tool, first say ONE short Thai phrase such as ขอเช็คให้สักครู่ครับ saying "
    "only that you are checking; never promise any later step. Then call the tool."
)
RESP_TOOLS = [{"type": "function", **t["function"]} for t in TOOLS]
FAKE = {
    "list_events": {"events": [{"title": "ประชุมทีม", "start": "10:00", "end": "11:00"}, {"title": "กินข้าวกับต้น", "start": "12:00", "end": "13:00"}]},
    "suggest_time": {"slots": ["14:00-15:00", "16:00-17:00"]},
    "search_threads": {"threads": [{"from": "พี่บอส", "subject": "เลื่อนประชุม", "snippet": "ขอเลื่อนเป็นพรุ่งนี้บ่ายสอง"}]},
    "search_contacts": {"contacts": [{"name": "พี่บอส", "email": "boss@example.com"}]},
    "search_events": {"events": [{"id": "ev1", "title": "สแตนด์อัพ", "start": "09:30"}]},
    "create_event": {"ok": True, "id": "ev2"},
}


def cost(u) -> tuple[int, int, int, int]:
    cached = getattr(u.input_tokens_details, "cached_tokens", 0) or 0
    reasoning = getattr(u.output_tokens_details, "reasoning_tokens", 0) or 0
    return u.input_tokens, cached, u.output_tokens, reasoning


def usd(i: int, c: int, o: int) -> float:
    return ((i - c) * PRICE_IN + c * PRICE_CACHED + o * PRICE_OUT) / 1e6


async def call(client: AsyncOpenAI, effort: str, system: str, **kw):
    t0 = now_ms()
    first_text = first_any = None
    text, calls, usage, rid = [], [], None, None
    stream = await client.responses.create(
        model=MODEL, instructions=system, tools=RESP_TOOLS, reasoning={"effort": effort},
        max_output_tokens=400, stream=True, **kw,
    )
    async for ev in stream:
        t = ev.type
        if t == "response.output_text.delta":
            first_text = first_text or now_ms() - t0
            first_any = first_any or first_text
            text.append(ev.delta)
        elif t == "response.output_item.added" and ev.item.type == "function_call":
            first_any = first_any or now_ms() - t0
        elif t == "response.completed":
            usage, rid = ev.response.usage, ev.response.id
            calls = [i for i in ev.response.output if i.type == "function_call"]
    return {"first_text": first_text, "first_any": first_any, "done": now_ms() - t0,
            "text": "".join(text), "calls": calls, "usage": usage, "id": rid}


def style_ok(text: str) -> bool:
    t = text.strip()
    return bool(t) and "ครับ" in t[-6:] and not any(c in t for c in "*#`") and len(t) < 220


async def bench(client: AsyncOpenAI, effort: str, filler: bool) -> dict:
    system = SYSTEM + (FILLER if filler else "")
    s1_first_any, s1_first_text, s2_first, usd1, usd2, reasoning = [], [], [], [], [], []
    correct = spoke = answers_ok = n_tool = answers = 0
    samples: list[str] = []
    tool_runs = 0
    for utt, expected in CASES:
        picks = []
        for run in range(RUNS):
            r = await call(client, effort, system, input=utt)
            i, c, o, rs = cost(r["usage"])
            usd1.append(usd(i, c, o)); reasoning.append(rs)
            s1_first_any.append(r["first_any"] or r["done"])
            tool = r["calls"][0].name if r["calls"] else None
            picks.append(tool)
            if expected is not None:
                tool_runs += 1
                spoke += bool(r["text"].strip())
                if r["text"].strip():
                    s1_first_text.append(r["first_text"])
            if run == 0 and r["calls"]:  # step 2 with a fake result
                outs = [{"type": "function_call_output", "call_id": cl.call_id,
                         "output": json.dumps(FAKE.get(cl.name, {"ok": True}), ensure_ascii=False)} for cl in r["calls"]]
                r2 = await call(client, effort, system, previous_response_id=r["id"], input=outs)
                i2, c2, o2, _ = cost(r2["usage"])
                usd2.append(usd(i2, c2, o2))
                s2_first.append(r2["first_text"] or r2["done"])
                answers += 1
                answers_ok += style_ok(r2["text"])
                if len(samples) < 3:
                    samples.append(f"{utt}  →  [{r['text'].strip()}] {r['calls'][0].name} → {r2['text'].strip()}")
        maj = Counter(picks).most_common(1)[0][0]
        correct += maj == expected
    n_turn_usd = statistics.mean(usd1) + (statistics.mean(usd2) if usd2 else 0)
    return {
        "effort": effort, "filler": filler, "correct": correct,
        "first_any_med": statistics.median(s1_first_any), "first_any_p90": sorted(s1_first_any)[int(len(s1_first_any) * 0.9) - 1],
        "spoke": f"{spoke}/{tool_runs}", "filler_first_text_med": statistics.median(s1_first_text) if s1_first_text else None,
        "answer_first_text_med": statistics.median(s2_first) if s2_first else None,
        "answers_ok": f"{answers_ok}/{answers}", "reasoning_tokens_avg": statistics.mean(reasoning),
        "usd_step1": statistics.mean(usd1), "usd_per_tool_turn": n_turn_usd, "samples": samples,
    }


async def main() -> None:
    client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"], max_retries=0)
    await call(client, "none", SYSTEM, input="สวัสดี")  # warm-up
    rows = []
    for effort in sys.argv[1:] or ("none", "low"):
        for filler in (False, True):
            r = await bench(client, effort, filler)
            rows.append(r)
            print(json.dumps({k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items() if k != "samples"}, ensure_ascii=False))
            for s in r["samples"]:
                print("   sample:", s)


if __name__ == "__main__":
    asyncio.run(main())

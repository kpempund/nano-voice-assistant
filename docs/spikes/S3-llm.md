# S3 — DeepSeek V4.1 Flash via TokenMe

Run: 2026-12-06, `uv run python -m spikes.s3_llm`, 10 ASR-style Thai cases × 3 runs × 3 variants, 12 Google-MCP-named tools, streaming.

## Summary

| variant | extra_body | accuracy | median TTFT | p90 TTFT | reasoning deltas |
|---|---|---|---|---|---|
| base | — | **9/10** | 2366 ms | 3663 ms | none |
| thinking_off_a | `{"thinking":{"type":"disabled"}}` | 9/10 | 2919 ms | 7109 ms | none |
| thinking_off_b | `{"chat_template_kwargs":{"thinking":false}}` | 8/10 | 2554 ms | 7796 ms | none |

Gateway probe (same session): plain `GET https://api.tokenme.limited/` 45–110 ms, TLS handshake ≈ 0.4 s; non-streaming chat with `max_tokens=1`: **4.7–8.8 s (median 5.3 s)**; one probe run failed with `APIConnectionError` (httpx ReadError).

## Findings

- **Tool choice passes** (9/10 base). The single miss: "สร้างนัดประชุมทีมวันจันทร์สิบโมงถึงสิบเอ็ดโมง" → model checks the calendar first (`list_events` / `suggest_time`) instead of `create_event` — defensible behaviour; a prompt line ("create directly when the user gives an exact time") would likely fix it.
- Contact lookup before emailing works (`search_contacts` 3/3).
- No-tool reply is short Thai ending in ครับ and uses the name นาโน: `สวัสดีครับ มีอะไรให้นาโนช่วยไหมครับ`.
- **No `reasoning_content` is emitted** in any variant, so thinking is already off; the two disable flags only add variance. → **Task 8 passes no `extra_body`.**
- **TTFT fails badly**: median ≈ 2.4 s vs ≤ 600 ms target. Network RTT is small, so the delay is inside TokenMe (queueing/gateway), not the model's reasoning. TokenMe also dropped a connection once.

## Verdict

**FAIL** against "≥ 9/10 correct, median TTFT ≤ 600 ms" — accuracy passes, latency fails.

Combined with S2 (TTS TTFB ≈ 2.3 s), TokenMe alone puts release→first-audio at ≈ 5 s, far above the 1.5 s target.

**Proposed (needs user decision — LLM swap is the user's call):** (a) ask TokenMe about a low-latency/dedicated route and re-measure; (b) call DeepSeek's official API directly (same model family) or another OpenAI-compatible host of `deepseek-v4.1-flash`; (c) accept ~5 s turns for v1. Re-run `spikes.s3_llm` against any candidate — it only needs a base URL and key.

## Raw output
```

### variant `base` extra_body=None
accuracy 9/10 · median TTFT 2366 ms · p90 3663 ms · reasoning seen: n
| utterance | expected | majority | runs | ok |
|---|---|---|---|---|
| พรุ่งนี้มีประชุมอะไรบ้าง | list_events | list_events | ['list_events', 'list_events', 'list_events'] | ✓ |
| วันศุกร์บ่ายช่วยหาเวลาว่างหนึ่งชั่วโมงให้หน่อย | suggest_time | suggest_time | ['suggest_time', 'suggest_time', 'suggest_time'] | ✓ |
| มีอีเมลจากพี่บอสเมื่อวานไหม | search_threads | search_threads | ['search_threads', 'search_contacts', 'search_threads'] | ✓ |
| ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุม | search_contacts | search_contacts | ['search_contacts', 'search_contacts', 'search_contacts'] | ✓ |
| ยกเลิกนัดกินข้าวกับต้นวันพุธ | search_events | search_events | ['search_events', 'search_events', 'search_events'] | ✓ |
| สร้างนัดประชุมทีมวันจันทร์สิบโมงถึงสิบเอ็ดโมง | create_event | list_events | ['list_events', 'list_events', 'suggest_time'] | ✗ |
| เลื่อนประชุมสแตนด์อัพพรุ่งนี้เป็นสิบโมงครึ่ง | search_events | search_events | ['search_events', 'search_events', 'search_events'] | ✓ |
| อ่านอีเมลล่าสุดจากจีเมลให้ฟังหน่อย | search_threads | search_threads | ['search_threads', 'search_threads', 'search_threads'] | ✓ |
| ตอบกลับอีเมลของคุณสมชายว่ารับทราบครับ | search_threads | search_threads | ['search_threads', 'search_threads', 'search_threads'] | ✓ |
| สวัสดีครับนาโน | None | None | [None, None, None] | ✓ |
no-tool reply: 'สวัสดีครับ มีอะไรให้นาโนช่วยไหมครับ'

### variant `thinking_off_a` extra_body={'thinking': {'type': 'disabled'}}
accuracy 9/10 · median TTFT 2919 ms · p90 7109 ms · reasoning seen: n
| utterance | expected | majority | runs | ok |
|---|---|---|---|---|
| พรุ่งนี้มีประชุมอะไรบ้าง | list_events | list_events | ['list_events', 'list_events', 'list_events'] | ✓ |
| วันศุกร์บ่ายช่วยหาเวลาว่างหนึ่งชั่วโมงให้หน่อย | suggest_time | suggest_time | ['suggest_time', 'suggest_time', 'suggest_time'] | ✓ |
| มีอีเมลจากพี่บอสเมื่อวานไหม | search_threads | search_threads | ['search_threads', 'search_threads', 'search_threads'] | ✓ |
| ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุม | search_contacts | search_contacts | ['search_contacts', 'search_contacts', 'search_contacts'] | ✓ |
| ยกเลิกนัดกินข้าวกับต้นวันพุธ | search_events | search_events | ['search_events', 'search_events', 'search_events'] | ✓ |
| สร้างนัดประชุมทีมวันจันทร์สิบโมงถึงสิบเอ็ดโมง | create_event | list_events | ['list_events', 'list_events', 'suggest_time'] | ✗ |
| เลื่อนประชุมสแตนด์อัพพรุ่งนี้เป็นสิบโมงครึ่ง | search_events | search_events | ['search_events', 'search_events', 'search_events'] | ✓ |
| อ่านอีเมลล่าสุดจากจีเมลให้ฟังหน่อย | search_threads | search_threads | ['search_threads', 'search_threads', 'search_threads'] | ✓ |
| ตอบกลับอีเมลของคุณสมชายว่ารับทราบครับ | search_threads | search_threads | ['search_threads', 'search_threads', 'search_threads'] | ✓ |
| สวัสดีครับนาโน | None | None | [None, None, None] | ✓ |
no-tool reply: 'สวัสดีครับ มีอะไรให้ช่วยครับ'

### variant `thinking_off_b` extra_body={'chat_template_kwargs': {'thinking': False}}
accuracy 8/10 · median TTFT 2554 ms · p90 7796 ms · reasoning seen: n
| utterance | expected | majority | runs | ok |
|---|---|---|---|---|
| พรุ่งนี้มีประชุมอะไรบ้าง | list_events | list_events | ['list_events', 'list_events', 'list_events'] | ✓ |
| วันศุกร์บ่ายช่วยหาเวลาว่างหนึ่งชั่วโมงให้หน่อย | suggest_time | suggest_time | ['suggest_time', 'suggest_time', 'suggest_time'] | ✓ |
| มีอีเมลจากพี่บอสเมื่อวานไหม | search_threads | search_threads | ['search_threads', 'search_threads', 'search_threads'] | ✓ |
| ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุม | search_contacts | None | ['search_contacts', None, None] | ✗ |
| ยกเลิกนัดกินข้าวกับต้นวันพุธ | search_events | search_events | ['search_events', 'search_events', 'search_events'] | ✓ |
| สร้างนัดประชุมทีมวันจันทร์สิบโมงถึงสิบเอ็ดโมง | create_event | suggest_time | ['suggest_time', 'suggest_time', 'suggest_time'] | ✗ |
| เลื่อนประชุมสแตนด์อัพพรุ่งนี้เป็นสิบโมงครึ่ง | search_events | search_events | ['search_events', 'search_events', 'search_events'] | ✓ |
| อ่านอีเมลล่าสุดจากจีเมลให้ฟังหน่อย | search_threads | search_threads | ['search_threads', 'search_threads', 'search_threads'] | ✓ |
| ตอบกลับอีเมลของคุณสมชายว่ารับทราบครับ | search_threads | search_threads | ['search_threads', 'search_threads', 'search_threads'] | ✓ |
| สวัสดีครับนาโน | None | None | [None, None, None] | ✓ |
no-tool reply: 'สวัสดีครับ ยินดีให้ช่วยครับ ต้องการให้ผมทำอะไรครับ'
```

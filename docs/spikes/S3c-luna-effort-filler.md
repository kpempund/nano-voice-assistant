# S3c — gpt-6-luna: reasoning effort (none / low / medium) × a spoken filler before tool calls

Run 2026-12-07 with `uv run python -m spikes.s3c_luna_effort`. The same 12 tools and 10 Thai cases as S3, 3 runs per case for the first step (30 requests per combination), and, on the first run of every tool case, a second step where a fake tool result is fed back and the model writes the spoken answer (9 per combination). About 160 requests in all.

**Why the Responses API:** on `/v1/chat/completions`, `gpt-6-luna` rejects function tools unless `reasoning_effort` is `none` (S3b). `low` with tools works only on `/v1/responses`, so all four combinations ran there for a fair comparison. Agent-relevant chat-endpoint numbers are in the second table.

**Filler instruction** (appended to the system prompt): "Before calling any tool, first say ONE short Thai phrase such as ขอเช็คให้สักครู่ครับ saying only that you are checking; never promise any later step. Then call the tool."

## Results (Responses API)

| effort | filler | spoke before the call | first model output, median / p90 | first spoken text | step 2: first text of the final answer | single-label tool choice (majority, of 10; a crude score, see the rescored table) | reasoning tokens / call | cost per tool turn |
|---|---|---|---|---|---|---|---|---|
| none | no | 0/27 | 573 / 795 ms | only after the tool: step 1 + tool + 1.05 s | 1055 ms | 9 | 0 | $0.000148 |
| none | **yes** | **27/27** | 529 / 617 ms | **525 ms** | 1053 ms | 8 | 0 | $0.000180 |
| low | no | 2/27 | 493 / 744 ms | only after the tool | 2648 ms | 9 | 10.6 | $0.000168 |
| low | yes | 27/27 | 573 / 1091 ms | 574 ms | 1174 ms | 8 | 15.7 | $0.000200 |
| medium | no | 3/27 | 1045 / 1675 ms | only after the tool | 1756 ms | 8 | 62.9 | $0.000207 |
| medium | **yes** | 27/27 | 693 / 1436 ms | 721 ms | 1222 ms | 8 | 75 | $0.000241 |

`medium` was added afterwards (same script, `uv run python -m spikes.s3c_luna_effort medium`, same 3 runs per case).

- **Time to first spoken word in a tool turn:** without the filler the user hears nothing until the tool call is complete, the tool has run and the second answer starts: about 0.5–0.6 s + tool time + 1.05 s, so **≥ 1.6 s plus the tool's own time**. With the filler the first word is at about 0.5 s, and the tool runs while it plays.
- **`low` does almost no reasoning here** (10–16 tokens per call) and buys nothing: the same tool-choice score, 13 % more cost, a worse p90 (1.09 s with the filler, against 0.62 s at `none`), and a final answer that took 2.6 s in one combination (no filler; n = 9, not explained).
- **`medium` is slower and dearer, with no gain.** It reasons 63–75 tokens per call. The first model output without the filler is 1.05 s (about twice `none`'s 0.57 s) and p90 1.4–1.7 s. Tool choice is 8/10 like the others. Cost is about 34–40 % above `none` ($0.000207 without the filler, $0.000241 with it). With the filler, the first spoken word comes at 0.72 s, against 0.53 s at `none`. Its final answers were fine (8/8 with the filler, 5/8 without; the crude style check again, n small).
- **Cost** uses $0.10 / $0.50 / $0.01 per million input / output / cached-input tokens, which comes from third-party price trackers (see sources), not OpenAI's own page: treat it as approximate. Reasoning tokens bill as output. A tool turn (both steps) costs **$0.00015–$0.00020**, i.e. **$0.15–$0.20 per 1,000 tool turns**. The filler adds about 22 % ($0.03 per 1,000 turns) plus about 35 TTS characters (about 0.35 Paxa credit).

## Tool choice on the endpoint the agent uses (chat completions, effort none, 6 runs per case)

| prompt | exact matches (of 54) |
|---|---|
| without filler | 45 |
| with filler | 50 |

**The filler does not hurt tool choice.** The weak spot is the same either way: "create a team meeting Monday 10–11" picks `suggest_time` or `list_events` about as often as `create_event` (2–3 of 6 correct in both), because the model checks free time first, which is arguably sensible. "Reply to Somchai's email" picked `search_contacts` 6/6 without the filler and `search_threads` 6/6 with it. These are test-expectation ambiguities to settle in the v1 tool descriptions, not filler regressions.

## Rescored: acceptable first steps, with the filler (`spikes/s3c_picks.py`, 6 runs per case, 60 per effort)

The tables above score the first tool call against **one** expected name. For ambiguous requests that is too strict, so I re-ran with a set of acceptable first steps per case (for example, "move the stand-up" accepts `search_events` or `list_events`; "reply to Somchai" accepts `search_threads` or `search_contacts`; "create a meeting" accepts a free-time check or a clarifying question) and read what the model said.

| effort | acceptable first step | API errors | first output, median / p90 | first spoken word | reasoning tokens / call | step 1 cost |
|---|---|---|---|---|---|---|
| none | 60/60 | 0 | 647 / 863 ms | 647 ms | 0 | $0.000084 |
| low | 60/60 | 0 | 582 / 885 ms | 587 ms | 12 | $0.000089 |
| medium | 58/60 | 2 | 889 / 1589 ms | 890 ms | 84 | $0.000124 |

- **The earlier "9 vs 8 of 10" was a scoring artifact.** In the cases where the efforts differed, none of the answers was wrong.
  - *Create a meeting Monday 10–11:* today is Monday 7 December, so "Monday" is ambiguous. `none` and `low` check free time first (`suggest_time` in 9 of 12 runs between them). `medium` asked "do you mean the 7th or the 14th?" in 4 of 6 runs, which is the most careful behaviour. No effort calls `create_event` straight away.
  - *Reply to Somchai:* `none` always searches the mailbox; `low` and `medium` usually look up the contact first (the reply needs the address). Both are valid.
  - *Move the stand-up:* `search_events` and `list_events` both find it.
- **`medium`'s two errors:** one HTTP 503, and one stream that ended after 4 s with no completion event and partial text. Earlier medium runs also hit one such failure, while `none` and `low` had none in about 400 requests. The sample is small and 503s may not depend on effort, but `medium` was the only effort that failed.
- **Speed and cost** repeat the earlier finding: `low` is about the same as `none` (+6 % cost, 12 reasoning tokens), `medium` is about 240 ms slower at the median, 700 ms slower at p90, and about 48 % dearer in step 1.
- Quality differences between efforts are small and unscored beyond tool choice. The ambiguity behaviour that `medium` shows can be requested from `none` in the persona ("if the day or time is ambiguous, ask first").

## Answer quality

Fake tool results were turned into short spoken Thai in every combination, for example `พรุ่งนี้มีประชุมทีม 10 โมงถึง 11 โมงครับ นอกจากนี้มีนัดกินข้าวกับต้น เที่ยงถึงบ่ายโมงครับ`. My automatic style check (ends with ครับ, no markdown, under 220 characters) passed 7/9, 8/9, 4/9 and 8/8 in the four rows; it is crude and n is small, so don't read the 4/9 as a real difference. What it did show: the model sometimes writes times as digits ("10:00–11:00 น.") and ends in "น." instead of ครับ. **The persona should say to phrase times in words and always end with ครับ.**

## Recommendation

- *Addendum: you later chose the Responses API with `low` (design D7); the agent now uses that. The recommendation below was the spike's.*
- **Keep `reasoning_effort="none"` on chat completions** (what the agent used at the time). `low` and `medium` don't pay for themselves, and both would need the Responses API.
- **Add the filler instruction to the persona** (design §5.1, §5.3). The code-side filler (a fixed phrase when a tool is slow) stays as a fallback.
- Test tool choice over several runs per case in v1, not one.

Sources for pricing (third-party, unconfirmed against OpenAI's page): [developers.openai.com model page](https://developers.openai.com/docs/models/gpt-6-luna), [eesel.ai pricing summary](https://www.eesel.ai/blog/gpt-6-luna-pricing), [pricepertoken.com](https://pricepertoken.com/pricing-page/model/openai-gpt-6-luna).

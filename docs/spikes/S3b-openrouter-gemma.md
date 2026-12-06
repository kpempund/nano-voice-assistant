# S3b — Gemma 4 26B A4B via OpenRouter (LLM latency alternative)

Run 2026-12-07 with `uv run python -m spikes.s3b_openrouter`. Same system prompt, 12 tools and 10 Thai cases as S3, 3 runs each (30 requests), streamed.

| Model | Tool choice | Median TTFT | p90 | Min / max |
|---|---|---|---|---|
| `google/gemma-4-26b-a4b-it` (paid, $0.0000000675 per prompt token) | **10/10** | **838 ms** | 1162 ms | 620 / 1968 ms |
| `google/gemma-4-26b-a4b-it:free` | not measurable | — | — | HTTP 429 "Provider returned error" on every attempt (4 tries over ~2 min) |
| *DeepSeek V4.1 Flash via TokenMe (S3, for comparison)* | *9/10* | *2366 ms* | | |

## Findings

- **The free route can't be used in practice.** It was rate-limited upstream every time. A voice turn can't depend on that, so I measured the paid route of the same model.
- **Paid Gemma 4 beats DeepSeek on both counts:** 10/10 tool choices (it checks contacts before emailing, and searches events before moving or cancelling one) and a TTFT 2.8× lower. No reasoning tokens are emitted. The no-tool reply to "สวัสดีครับนาโน" was `สวัสดีครับ มีอะไรให้ผมช่วยไหมครับ`: short, polite, ends in ครับ.
- **It doesn't reach 1.5 s end to end yet:** TTFT 0.84 s plus ASR ≈ 0.1–0.8 s leaves almost nothing for TTS, whose own TTFB is still 2–7 s through TokenMe (S2). The LLM is no longer the bottleneck once this is swapped in; TTS is.
- Cost is negligible (the whole run used about $0.002 of the key's $1 limit).
- Caveat: n = 30 requests at one time of day; the max of about 2 s shows tail variance.

## Not done / needs your decision

Swapping the LLM is your call (design §3 is unchanged). If you choose it, `make_llm` needs a small `openrouter` variant (`base_url=https://openrouter.ai/api/v1`, `OPENROUTER_API_KEY`).

## Addendum: provider routing (OR_PROVIDER_SORT)

OpenRouter's `provider.sort` makes no real difference (same 30-request test, 10/10 tools in every case):

| routing | median TTFT | p90 | max |
|---|---|---|---|
| default | 838 ms | 1162 ms | 1968 ms |
| `sort: latency` | 780 ms | 1331 ms | 2753 ms |
| `sort: throughput` | 812 ms | 1892 ms | 3052 ms |

The differences are within noise, so the default routing is fine.

## Addendum: free route with the user's own Google AI Studio key (BYOK)

After adding a Google AI Studio key in OpenRouter, the 429s stop (responses carry `is_byok: true`) but Google answers **503 "This model is currently experiencing high demand"** on roughly half of the requests. A 12-request sample succeeded 6 times in about 1.0–3.2 s (small requests, no tools); the full benchmark (30 streamed requests with tools) failed 20 of 30 and scored 3/10 on the remaining answers.

**Verdict: the free route is not usable for voice.** The failures are capacity on Google's side, not a rate limit of ours, so they can't be fixed by more quota. Use the paid route (`google/gemma-4-26b-a4b-it`, median TTFT 838 ms, 0 errors in 90 requests across three runs) or add a retry/fallback to it.

## Addendum: OpenAI `gpt-6-luna` direct (user request)

Run with `S3B_PROVIDER=openai OPENAI_EFFORT=none uv run python -m spikes.s3b_openrouter gpt-6-luna`. Same 30 streamed requests with the 12 tools.

| model | effort | tool choice | median TTFT | p90 | min / max | errors |
|---|---|---|---|---|---|---|
| `gpt-6-luna` | `none` | 9/10 | **643 ms** | 848 ms | 539 / 1507 ms | 0 |
| `gpt-6-luna` | default or `low` | not usable | | | | HTTP 400 |
| `google/gemma-4-26b-a4b-it` (paid, from above) | n/a | 10/10 | 838 ms | 1162 ms | 620 / 1968 ms | 0 |

- **Tool calls need `reasoning_effort: "none"` on `/v1/chat/completions`.** Any other setting returns 400 ("Function tools with reasoning_effort are not supported… use /v1/responses or set reasoning_effort to 'none'"). `minimal` is not accepted either. The model also rejects `max_tokens` and needs `max_completion_tokens`. Using higher effort would mean moving to the Responses API.
- **The one miss** was "ตอบกลับอีเมลของคุณสมชายว่ารับทราบครับ" (reply to Somchai's email): it called `search_contacts` in all three runs where S3 expects `search_threads`. That is arguably a sensible first step (resolve who "คุณสมชาย" is), so treat it as a test-case ambiguity rather than a real failure.
- **Greeting reply:** `สวัสดีครับ ยินดีช่วยครับ`: short, polite, ends in ครับ.
- Caveat: n = 30 requests at one time of day.

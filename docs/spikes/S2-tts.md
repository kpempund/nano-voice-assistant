# S2 — Paxa TTS Flash v2 via TokenMe

Run: 2026-12-06, `uv run python -m spikes.s2_tts`, voice `kaprao`, model `paxa/paxa-tts-flash-v2`, from the dev laptop (Thailand).

## Results

| phrase | median TTFB ms | median total ms | content-type | wav ok | sample_rate passthrough | language ok | fixture |
|---|---|---|---|---|---|---|---|
| p1 | 2919 | 4968 | audio/wav | True | no (0.96) | yes | wav |
| p2 | 2036 | 3460 | audio/wav | True | no (0.98) | yes | wav |
| p3 | 2446 | 4850 | audio/wav | True | no (1.01) | yes | wav |
| p4 | 3170 | 4737 | audio/wav | True | no (1.09) | yes | wav |
| p5 | 1656 | 3251 | audio/wav | True | no (0.99) | yes | wav |
| p6 | 2177 | 3201 | audio/wav | True | no (0.95) | yes | wav |

Overall median TTFB **2311 ms**.

Follow-up probe (p1, 3 runs each):

| variant | TTFB ms | total ms |
|---|---|---|
| wav | 1449 / 2617 / 4859 | 2657 / 4186 / 6451 |
| mp3 | 2342 / 2826 / 3775 | 4350 / 6039 / 6894 |
| opus | 2507 / 1509 / 642 | 5637 / 2489 / 2413 |
| wav + `stream: true` | 2659 / 2120 / 1906 | 4574 / 4090 / 3809 |
| short clause "ได้ครับ" (wav) | 2790 / 2094 / 2483 | — |

## Findings

- **`response_format="pcm"` is rejected** by TokenMe: `400 response_format must be mp3, opus, or wav`. → `make_raw_tts` now defaults to **`wav`** (24 kHz mono pcm16 with a streaming header; the LiveKit plugin decodes `audio/wav`).
- The wav comes back with Paxa's streaming header (size fields = 0xFFFFFFFF), so audio *is* streamed — the delay is before the first byte.
- `sample_rate` is **not** passed through (byte ratio ≈ 1.0 instead of ≈ 0.67). Output is always 24 kHz.
- `language` is accepted (no error); its effect on readings is not measurable here.
- Latency is high **and** highly variable (0.6–4.9 s), and does not scale with text length (a 7-char clause takes ~2.5 s). Format does not fix it.
- Mixed Thai/English reading of `p6.wav` ("Google Calendar"): **pending — the user needs to listen** to `agent/tests/fixtures/audio/p6.wav`.

## Verdict

**FAIL** against "TTFB ≤ 400 ms". With a ~2.3 s TTS first byte, the ≤ 1.5 s release→first-audio target (design §5.5) is unreachable through TokenMe regardless of ASR/LLM speed.

**Proposed (needs user decision):** move the planned upgrade forward — Paxa **direct** WebSocket TTS (`wss://api.paxalabs.com/v1/tts/live`, separate Paxa key) as the v1 TTS path, and re-measure TTFB there before deciding. Alternative: accept the latency for v1, or ask TokenMe whether a lower-latency route exists.

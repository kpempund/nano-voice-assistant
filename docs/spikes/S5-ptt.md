# S5 — Manual push-to-talk turns end to end

**Status: the mechanics PASS, the latency FAILS.** Run 2026-12-06 with `uv run python -m spikes.s5_ptt` against `infra/docker-compose.yml` (`livekit` v1.13.11 in `--dev` mode, `asr` at `latency_ms=1040`) and `uv run python -m nano.main dev`.

The harness joins a room as a user and publishes fixtures `p1`–`p5` at real-time pace. For each one it calls `start_turn`, then `end_turn` (which returns the ASR transcript). It times the gap from release to the first loud frame of the agent's audio (RMS > 500). Then it starts a turn 0.5 s into a reply to measure barge-in.

## Results

| phrase | transcript returned by `end_turn` | release → first audio | asr | LLM TTFT | TTS TTFB |
|---|---|---|---|---|---|
| p1 | พรุ่งนี้มีประชุมอะไรบ้าง (exact) | 11.96 s | 0.99 s | 5.19 s | 4.37 s |
| p2 | ช่วยหาเวลาว่างวันศุกร์ช่วงบ่ายให้หน่อย (exact) | 8.43 s | 0.38 s | 4.00 s | 3.17 s |
| p3 | นัดประชุมทีมวันจันทร์สิบโมงเช้า (exact) | 11.13 s | 0.35 s | 2.95 s | 7.53 s |
| p4 | มีอีเมลจากพี่บอสเมื่อวานไหม (exact) | 7.91 s | 0.84 s | 2.19 s | 3.02 s |
| p5 | ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุม**กัน**บ่ายสามโมง (ref: …ประชุม**เป็น**บ่ายสามโมง) | 8.50 s | 0.08 s | 3.31 s | 3.94 s |

- **Median release → first audio: 8.5 s** (n=5). The target is ≤ 1.5 s.
- **Barge-in:** the agent's audio stopped **40 ms** after `start_turn`.
- The columns asr + LLM TTFT + TTS TTFB come from the agent's `turn_latency` log line. They add up to within about 0.3 s of the harness's total, so the breakdown is consistent.

**Where the time goes:** TokenMe accounts for about 85 % of every turn. LLM TTFT is 2–5 s and TTS TTFB is 3–7.5 s, matching the S2 and S3 failures. ASR plus LiveKit transport is about 0.1–1.0 s.

## Bugs found and fixed while running S5

1. **The final transcript never arrived; every commit hit the timeout.**
   - Cause: `TyphoonSTT` didn't declare `STTCapabilities(manual_flush=True)`. Without that flag, `commit_user_turn` pushes silence instead of flushing the stream. Our stream only sends `input_audio_buffer.commit` on a flush, so the final never came.
   - Fix: declare the capability. Covered by `test_declares_manual_flush_so_manual_commits_flush_the_stream`.
2. **The first turn blocked the job's event loop for 11 s,** importing `numpy.fft` lazily.
   - Fix: a `prewarm` setup function imports it, plus `jiter` and the OpenAI streaming module. Covered by `test_server_prewarms_slow_imports`.
3. **TTS TTFB was always null.** `TTSMetrics` (through `StreamAdapter`) arrives after the first audio frame. Fix: the turn line is now logged when speaking ends.
4. **The worker didn't load `.env` at startup,** so it had no `LIVEKIT_URL`. Fix: call `load_settings()` before `run_app`.
5. **Harness artifact, not an agent bug:** `rtc.AudioSource` has a default send queue of 1 s. That last second was still in flight at `end_turn`, so every transcript lost its tail (shown by the instrumented `audio_ms`). Fix: the harness uses `queue_size_ms=50` and releases 0.15 s after playout, like a person letting go of the button.

## Findings for v1

- **Live ASR finalize is slower than S4 suggested.** Commit → final took 76–839 ms here, against 34–84 ms in S4. Short utterances are slowest: about 0.8 s for 1.9–2.1 s of audio, under 0.1 s for 3.2 s or more. Our hypothesis is that the server's first chunk at `latency_ms=1040` needs about 2.5–3 s of stream before it can emit, and a short commit pays the rest. This is unverified. Worth comparing finalize at `latency_ms=480` in the live pipeline, since accuracy there was 10 % CER.
- `COMMIT_TIMEOUT_S` is now **2.5 s**: worst finalize plus flush delivery is about 1.2 s.
- **Release tail.** A real mic has no 1 s queue, but WebRTC still delivers the last ~50–200 ms of audio after the release RPC. `end_turn` disables input right away. The v1 agent should wait about 0.2 s before disabling input and committing, or the UI should delay the release RPC, so a word cut at the release isn't lost.
- An 0.8 s event-loop block (`_weakrefset`, likely GC) appears once per session. Worth a look in v1.
- The agent says "I can't access your calendar yet" because S5 runs without tools. That is expected.

## Instrumentation kept

`nano.stt.typhoon` logs `typhoon commit {audio_ms, wall_ms}` and `typhoon final {finalize_ms}` at DEBUG level.

## Addendum: re-run with `gpt-6-luna` (2026-12-07)

The agent's LLM switched from DeepSeek via TokenMe to OpenAI `gpt-6-luna` (`reasoning_effort="none"`, see S3b). Same harness, 5 phrases plus barge-in:

| turn | release → first audio | asr | LLM TTFT | TTS TTFB |
|---|---|---|---|---|
| 1 (cold) | 12.03 s | 1.00 s | 1.10 s | **8.23 s** |
| 2 | 3.13 s | 0.34 s | 0.98 s | 1.60 s |
| 3 | 3.65 s | 0.34 s | 0.73 s | 2.37 s |
| 4 | 2.67 s | 0.87 s | 0.68 s | 1.00 s |
| 5 | 3.19 s | 0.06 s | 0.84 s | 1.75 s |
| 6 | 3.70 s | 0.91 s | 0.74 s | 1.96 s |

- **Median release → first audio: 3.6 s** (was 8.5 s with DeepSeek). Barge-in stops the audio in 60 ms.
- **The LLM is no longer the bottleneck** (0.7–1.1 s). TTS TTFB (Paxa via TokenMe) is the largest part: 1.0–2.4 s warm, and **8.2 s on the first request of a session**.
- The 1.5 s target is still out of reach: the best turn was 2.7 s. The remaining levers are the TTS (Paxa's direct WebSocket, a warm-up request at session start) and sending only the first clause to TTS sooner.

## Addendum: re-run with direct Paxa WebSocket TTS (2026-12-07)

The agent's TTS switched from Paxa-via-TokenMe to `PaxaTTS` (`WS /v1/tts/live`, see S2b). LLM unchanged (`gpt-6-luna`).

| turn | release → first audio | asr | LLM TTFT |
|---|---|---|---|
| 1 (cold) | 4.38 s | 1.13 s | 2.00 s |
| 2 | 1.63 s | 0.23 s | 0.77 s |
| 3 | 1.94 s | 0.37 s | 1.04 s |
| 4 | 3.02 s | 0.66 s | 1.89 s |
| 5 | 2.20 s | 0.04 s | 1.41 s |
| 6 | 2.39 s | 0.93 s | 0.99 s |

- **Median release → first audio: 2.5 s** (was 3.6 s with the TokenMe voice, 8.5 s originally). Best turn 1.6 s. The cold first turn is no longer anomalous (4.4 s, mostly the LLM). Barge-in stops the audio in 60 ms.
- **The LLM's time to first token is the largest part now** (0.8–2.0 s inside the agent, against 0.64 s in the isolated S3b run; the persona prompt and varying load add to it), then ASR finalize.
- **Free-tier rate limit hit:** one turn failed mid-reply with `{"type":"error","code":"rate_limited","retry_after":15}` (10 requests/min). The plugin raised `APIStatusError(429)` after partial audio, as designed. v1 needs a spoken apology and a paid plan or fewer clauses per reply.
- `tts_ttfb_ms` in the `turn_latency` log is `null` for this streaming plugin (the TTS metric isn't emitted before speech ends); it should be read from the plugin's own timestamps in v1.

## Addendum: v1 agent end-to-end run (Responses `low` over WebSocket, tools, scenarios) (2026-12-07)

The full v1 agent (`gpt-6-luna` on the Responses API, `reasoning_effort="low"`, WebSocket; direct Paxa TTS; Typhoon ASR; `workspace-mcp` 2.8.0 run locally on `127.0.0.1:8001` with real Google credentials) driven by the extended `agent/spikes/s5_ptt.py`. The harness now prints each `nano.events` message as a one-line summary (types, counts, codes; never card contents) and runs: empty tap, 6 phrases, a tool turn, barge-in, and an ASR outage. It spaces turns by 8 s, and waits 60 s before the tool turn, the barge-in and the post-outage turn, so the Paxa free-tier limit of 10 requests/min does not distort the results.

### Per-turn release → first audio (harness-side; agent-side stage times from the `latency` event)

| turn | release → first audio | asr_ms | llm_ttft_ms | tts_first_ms | tool call (events) |
|---|---|---|---|---|---|
| p1 | 3.91 s | 1040 | 1191 | 162 | `get_events`, card, 0 items |
| p2 | 2.43 s | 411 | 1133 | 149 | `query_freebusy` |
| p3 | 2.15 s | 348 | 977 | 134 | none |
| p4 | 2.79 s | 847 | 794 | 164 | `search_gmail_messages`, card, 0 items |
| p5 | 2.70 s | 109 | 1168 | 135 | `search_contacts` |
| p6 | 1.63 s | 90 | 491 | 140 | none (`tts_rate_limited` once, see below) |

- **Median release → first audio: 2.6 s** (n=6, 1.6 – 3.9 s), against 2.5 s in the previous addendum (chat completions, `none`, no tools). Responses `low` with the full persona and 10 tools did not make the first-audio time better or worse in a way this sample can resolve. The first-audio time on turns with a tool call is the filler phrase, so it stays in the same range.
- Two runs before this one (kept in the notes) gave medians of 2.9 s and 2.8 s; they were affected by the ASR cold start (below).
- Barge-in: audio stopped 59 ms after `start_turn`.
- The agent-side `tts_first_ms` (about 0.12 – 0.17 s) is now read from the plugin's own timestamps. The old `null` is fixed.

### Scenarios

- **Tool turn** (`p1` on a fresh session via `new_session`): first audio at 3.95 s after release (the filler), events `tool_call get_events running` at +2.7 s, `card events, 0 items` at +3.2 s, `tool_call get_events done`, then the spoken answer, last audio at 9.9 s. **No error events**, so no Paxa `concurrency_limited` between the filler and the answer. (Without `new_session` the model answered from the earlier p1 turn without calling the tool, which is correct behaviour but not the scenario.)
- **Empty tap:** `end_turn` returned `''` in **2.69 s (first tap) and 2.68 s (second tap)**, against the target of under 0.5 s. No reply, no error. **Not met.** The agent log shows `typhoon commit {audio_ms: 164, ...}` followed by a final: the tap still carries about 164 ms of audio (the 0.2 s release wait plus tail frames), so the ASR is asked to finalize it, and the first tap also has to open the stream. It did not get faster on the second tap, so the cost is the commit wait, not a cold connection. Recorded as a concern for follow-up; agent code was not changed in this task.
- **ASR stopped:** after `docker compose stop asr`, one turn gave `end_turn ''`, an `error` event `code=stt_error`, a spoken apology, and a `latency` event. The session stayed alive (no close, no reconnect). After `start asr` and a 20 s wait, three throwaway warm-up turns each failed with `stt_error` (empty transcript, 2.5 s connect timeout); after a further 60 s the next turn worked normally (transcript returned, `query_freebusy`, answered, release → first audio 4.2 s). So the session survives an ASR outage and the next turn answers, but **the restarted container needs roughly 1.5 – 2 min before turns succeed**.

### Findings and error codes

- **ASR cold start (two earlier runs):** with `asr` freshly started, the agent's warm-up (`health asr ok=True` after about 8 s) did not prevent the first three real turns from failing with `stt_error` ("timed out connecting to Typhoon ASR", 2.5 s) and the spoken apology; from the fourth turn (about 80 s in) turns worked. The warm-up connection succeeds, but a later real connection still blocks while the model loads. Needs a longer wait or a readiness check that opens a real utterance.
- **Paxa:** `tts_rate_limited` (HTTP 429, `retry_after` 19 s) once, on the sixth phrase of the run, about 100 s into a sequence of 8-s-spaced turns with multi-clause replies, even with the spacing. It cut the reply short after partial audio, as designed. No `concurrency_limited` seen in any run.
- No `llm_error`, no MCP errors. Card events carried 0 items for tomorrow's calendar and for the mail search.
- `search_contacts` was called for p5 ("send mail to พี่บอส"); no `confirm` event appeared in that turn because the model asked a follow-up first.

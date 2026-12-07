# Spike results (design §13)

| Spike | Question | Status | Result | Doc |
|---|---|---|---|---|
| S1 | Google official MCP with personal Gmail + elicitation from code | partial pass: Calendar/People work; Gmail hides received mail; no elicitation | Calendar (9 tools) and People (3) work; Gmail returned 1 of 20 inbox messages (only mail you sent); no elicitation sent; resolved by S1b | [S1-google-mcp.md](S1-google-mcp.md) |
| S1b | `workspace-mcp` as the Google layer (after S1's Gmail problem) | pass: received mail visible; calendar, contacts work | 10 of 10 inbox messages visible; mail search 0.56–1.26 s, calendar 0.5 s, contacts 0.3–0.7 s; no elicitation | [S1b-workspace-mcp.md](S1b-workspace-mcp.md) |
| S2 | Paxa TTS via TokenMe: pcm / sample_rate / language passthrough, TTFB, mixed reading | **fail** | TTFB median 2.3 s (0.6–4.9 s); pcm rejected → wav; sample_rate not passed | [S2-tts.md](S2-tts.md) · direct: [S2b](S2b-paxa-direct.md) |
| S2b | Paxa called directly (HTTP stream and WS /v1/tts/live), pcm | **pass** | TTFB median ~100 ms (23× faster than via TokenMe); free tier 10 req/min, 1 concurrent | [S2b-paxa-direct.md](S2b-paxa-direct.md) |
| S3 | DeepSeek V4.1 Flash via TokenMe: tool choice, TTFT, thinking off | **fail** (latency) | 9/10 tools; median TTFT 2.4 s; no reasoning emitted, no extra_body needed | [S3-llm.md](S3-llm.md) · |
| S3b | Gemma 4 26B A4B via OpenRouter (user-requested alternative) | **pass** (paid route) | gpt-6-luna direct (effort none): 9/10 tools, TTFT 643 ms (**adopted**); Gemma 4 paid 10/10, 838 ms; free routes unreliable | [S3b-openrouter-gemma.md](S3b-openrouter-gemma.md) |
| S3c | gpt-6-luna effort none vs low × spoken filler before tool calls | **done** | filler 27/27 vs 0/27, first word ~0.5 s, tool choice not worse; `low` judged not worth it at the time (later you chose `low` on the Responses API, design D7); ~$0.15–0.20 per 1,000 tool turns | [S3c-luna-effort-filler.md](S3c-luna-effort-filler.md) |
| S4 | Typhoon streaming-115M on RTX 4050: finalize latency, CER | **pass** | finalize ≤ 84 ms after commit at any latency; latency_ms=1040 → median CER 0 % (480: 10 %, 80: unusable) | [S4-asr.md](S4-asr.md) |
| S5 | Manual PTT turns end to end: release→first audio, barge-in | **mechanics pass / latency fail** | 5/5 transcripts complete; barge-in stops audio in 40 ms; median release→first audio 8.5 s (TokenMe LLM+TTS ≈ 85 %); 4 agent bugs fixed  · with gpt-6-luna: median 3.6 s; with direct Paxa TTS: **median 2.5 s** (1.6–4.4 s) | [S5-ptt.md](S5-ptt.md) |

| [S3-llm.md](S3-llm.md) |# Spike results (design §13)
| [S3-llm.md](S3-llm.md) |
| [S3-llm.md](S3-llm.md) || Spike | Question | Status | Result | Doc |
| [S3-llm.md](S3-llm.md) ||---|---|---|---|---|
| [S3-llm.md](S3-llm.md) || S1 | Google official MCP with personal Gmail + elicitation from code | pending | | [S1-google-mcp.md](S1-google-mcp.md) |
| [S3-llm.md](S3-llm.md) || S2 | Paxa TTS via TokenMe: pcm / sample_rate / language passthrough, TTFB, mixed reading | **fail** | TTFB median 2.3 s (0.6–4.9 s); pcm rejected → wav; sample_rate not passed | [S2-tts.md](S2-tts.md) |
| [S3-llm.md](S3-llm.md) || S3 | DeepSeek V4.1 Flash via TokenMe: tool choice, TTFT, thinking off | **fail** (latency) | 9/10 tools; median TTFT 2.4 s; no reasoning emitted, no extra_body needed | [S3-llm.md](S3-llm.md) · |
| [S3-llm.md](S3-llm.md) || S3b | Gemma 4 26B A4B via OpenRouter (user-requested alternative) | **pass** (paid route) | 10/10 tools; median TTFT 838 ms vs 2366 ms; free route 429s | [S3b-openrouter-gemma.md](S3b-openrouter-gemma.md) |
| [S3-llm.md](S3-llm.md) || S4 | Typhoon streaming-115M on RTX 4050: finalize latency, CER | **pass** | finalize ≤ 84 ms after commit at any latency; latency_ms=1040 → median CER 0 % (480: 10 %, 80: unusable) | [S4-asr.md](S4-asr.md) |
| [S3-llm.md](S3-llm.md) || S5 | Manual PTT turns end to end: release→first audio, barge-in | **mechanics pass / latency fail** | 5/5 transcripts complete; barge-in stops audio in 40 ms; median release→first audio 8.5 s (TokenMe LLM+TTS ≈ 85 %); 4 agent bugs fixed | [S5-ptt.md](S5-ptt.md) |

# S4 — Typhoon streaming-115M on RTX 4050: finalize latency and CER

**Status: PASS.** Run 2026-12-06 with `uv run python -m spikes.s4_asr --latency-ms {480,80,1040}`.

## Setup

- Container `asr` (`services/asr`, `infra/docker-compose.yml`), upstream `warit-s/typhoon-asr-streaming@96d786b`, torch 2.6.0+cu124.
- The model uses about 760 MiB of VRAM: 1043 MiB in use before it loads, 1801 MiB after, on a 6 GB card.
- Input: fixtures `p1`–`p6` (24 kHz Paxa TTS, resampled to 16 kHz), streamed at real-time pace in 20 ms frames, then `input_audio_buffer.commit`.
- One warm-up utterance per run is not counted.
- **finalize ms** = time from `commit` sent to `…transcription.completed` received. This is the delay push-to-talk adds after the button is released.

## Results

| latency_ms | median finalize | max finalize | first delta | median CER |
|---|---|---|---|---|
| 80 | 8 ms | 14 ms | mostly none | **92 %** (unusable; mostly empty) |
| 480 | 70 ms | 77 ms | ~815 ms | 10.1 % |
| **1040** | **79 ms** | **84 ms** | ~1370 ms | **0.0 %** |

Transcripts at 1040:

| file | reference | transcript | CER |
|---|---|---|---|
| p1 | พรุ่งนี้มีประชุมอะไรบ้าง | พรุ่งนี้มีประชุมอะไรบ้าง | 0 % |
| p2 | ช่วยหาเวลาว่างวันศุกร์ช่วงบ่ายให้หน่อย | ช่วยหาเวลาว่างวันศุกร์ช่วงบ่ายหน่อย | 7.9 % |
| p3 | นัดประชุมทีมวันจันทร์สิบโมงเช้า | (exact) | 0 % |
| p4 | มีอีเมลจากพี่บอสเมื่อวานไหม | (exact) | 0 % |
| p5 | ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุมเป็นบ่ายสามโมง | (exact) | 0 % |
| p6 | เปิด Google Calendar แล้วดูตารางสัปดาห์หน้า | เปิดกูโกแครนเดอร์แล้วดูตารางสัปดาห์หน้า | 35 % |

At 480 the model makes real mistakes, for example วันศุกร์ (Friday) → วันสอง and บ่ายสามโมง (3 pm) → บาทซ้ําโมง. At 1040 those errors disappear.

## Findings

1. **Finalize costs the same at every setting.** The server flushes on `commit` in under 100 ms. The `latency_ms` setting only changes how fast interim (partial) results arrive, and push-to-talk doesn't use them. We pick the setting by accuracy, so **1040**.
2. **English product names come out as Thai letters.** "Google Calendar" becomes กูโกแครนเดอร์. The persona already warns the LLM about this. The v1 text tests should include such inputs.
3. **The first connection after a container start loads the model** and blocks the server's event loop. The keepalive ping then times out (close code 1011), so clients need `ping_interval=None`. The v1 agent should send a warm-up connection at worker start, so the first real turn doesn't hit the commit timeout.
4. **One stream at a time** (`server_busy` otherwise). That's fine for one user. It does mean the S4 script and a running agent can't share the server.

## Caveats

- The fixtures are synthetic TTS, not a human voice. Recording your own `p1`–`p6` into `agent/tests/fixtures/audio/human/` (the script picks them up automatically) would confirm the CER result.
- n = 6 per setting.

## Decisions applied

- `ASR_LATENCY_MS` default 480 → **1040** (`nano/config.py`, `.env.example`).
- `COMMIT_TIMEOUT_S` 3.0 → **1.5 s**. This only limits how long we wait when something fails; a normal turn finalizes in under 0.1 s.
- The Typhoon plugin integration test passes against the live container.

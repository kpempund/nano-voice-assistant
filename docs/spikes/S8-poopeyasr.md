# S8 — Paxa PoopeyASR against Typhoon (2026-12-28)

`agent/spikes/s8_poopeyasr.py` through the running `asr` service, RTX 4050 Laptop. The audio is the
six phrase fixtures (TTS speech, resampled to 16 kHz as the agent does), each clean, at a tenth of
the level, and with white noise 10 dB under it. CER ignores spaces and letter case.

| | Typhoon | PoopeyASR |
|---|---|---|
| Mean CER, clean | 1.2% | 0.4% |
| Mean CER, quiet | 1.2% | 0.4% |
| Mean CER, noise | 5.8% | 0.4% |
| Median time per utterance | 83 ms | 37 ms |
| One 44 s clip | CER 1.4%, 3.9 s | CER 0.5%, 0.4 s |
| GPU memory | about 0.75 GB | about 0.25 GB |

PoopeyASR on the CPU (4 threads): 43 ms for 2 s of audio, 285 ms for 20 s.

- Its only error is one English word: "เปิดgoogle calender" for "เปิด Google Calendar". It writes
  English in lower case and joins it to the Thai with no space.
- With noise, Typhoon wrote "กูโก้แคลนเดอร์" for the same words; PoopeyASR kept them in English.
- Boost "google calendar" corrected "calender". Boost "พี่บอย" did not turn "พี่บอส" into it.

**Limits of this measurement:** six short phrases of synthetic speech. It says nothing about a real
voice, a real room or a far microphone (the model page reports over 45% CER on far-microphone
meetings). Try it with your own voice before changing the default.

## Save on the running stack

With Playwright and a fake microphone, in one conversation: a calendar question on Typhoon and
OpenAI; Save to PoopeyASR, Claude Code and ค่ะ, after which the next turn used all three with the
history kept; Save back while Nano was replying, which answered "switches after this reply" and
took effect on the turn after.

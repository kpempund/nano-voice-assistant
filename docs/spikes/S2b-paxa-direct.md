# S2b — Paxa TTS called directly (no TokenMe)

Run 2026-12-07 with `uv run python -m spikes.s2b_paxa_direct`. Model `paxa-tts-flash-v2`, voice `kaprao`, `pcm` at 24 kHz, six short Thai clauses (one mixed Thai/English), one request every 7 s to stay under the free tier's 10 requests/min.

| path | median time to first audio | min / max | n |
|---|---|---|---|
| `POST /v1/tts` with `stream: true` | **99 ms** | 90 / 191 ms | 6 |
| `WS /v1/tts/live` (one connection, one `flush` per clause) | **101 ms** | 87 / 137 ms | 6 |
| *TokenMe → Paxa (S2, for comparison)* | *2311 ms* | *642 / 4859 ms* | |

- **About 23× faster than through TokenMe**, with no spread: no request took longer than 191 ms. Whole clauses finished in 106–357 ms.
- **`pcm` and `sample_rate` work directly** (they are rejected or ignored via TokenMe), so there is no WAV header to decode and no TokenMe User-Agent workaround.
- Both paths are fast enough to meet the budget (first Thai clause → first audio 0.3–0.4 s) with room to spare. A custom LiveKit TTS plugin would use the HTTP stream per clause, or the WebSocket to keep a single connection.

## Constraints to plan for

- **Free tier:** 10 requests/min, **1 concurrent request**, 100 credits (10 credits per 1,000 characters, so about 10,000 characters in all). Each WebSocket `flush` leg counts as one request. A reply split into 2–3 clauses uses 2–3 requests, so the free tier supports roughly 3–4 spoken replies a minute, and only one clause can be synthesized at a time. A paid plan raises both limits.
- An interrupted reply should send `cancel` on the WebSocket (instant, per the docs) instead of waiting for the HTTP stream to finish.
- Not yet checked: whether the 1-concurrent limit makes the second clause wait for the first to finish synthesizing (clauses finish in ~0.1–0.35 s, so it probably adds little). Mixed Thai/English pronunciation of "Google Calendar" is still unlistened.

## Next (needs the user's go-ahead)

Build `nano/tts/paxa_direct.py` (a streaming `tts.TTS` for LiveKit) with a unit test against a fake server, switch `make_tts`, add `PAXA_API_KEY` to `Settings`, and re-run S5.

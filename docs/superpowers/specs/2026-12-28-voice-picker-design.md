# Choosing Nano's voice on the Settings page

Approved in conversation on 2026-12-28.

## Intent

- Under **Voice engine** on the Settings page, a second field picks which voice Nano speaks with.
- A button next to it plays a sample before saving.

## Facts that shape it

- The voice is fixed in code today: `kaprao` (`agent/nano/tts/paxa_direct.py`) and, for Wayu,
  `WAYU_VOICE` on the server (`f_young_warm`).
- Paxa TTS Flash v2 has 50 catalog voices (26 female, 24 male). The catalog has no sample audio.
- Wayu has 12 voices: `f_elderly_low`, `f_elderly_soft`, `f_mid_clear`, `f_mid_warm`,
  `f_teen_bright`, `f_young_bright`, `f_young_clear`, `f_young_warm`, `m_elderly_deep`,
  `m_mid_warm`, `m_teen_bright`, `m_young_clear`.
- `nano-api` has neither the Paxa key nor the Wayu address today.

## Approaches

- **A, chosen:** the voice lists live in the code, as the AI model lists do. The page needs no
  network to open; a voice Paxa adds later is added by hand.
- **B:** `nano-api` fetches Paxa's catalog. Always current, but one more thing that can fail, and
  Wayu still needs its own list.

## Design

- **Settings:** `paxa_voice` (default `kaprao`) and `wayu_voice` (default `f_young_warm`), so each
  engine remembers its own.
- **Voice card:** a **Voice** field under **Voice engine**, listing that engine's voices grouped
  female and male, with a **Listen** button. The Persona card shows the chosen voice.
- **Particle:** choosing a voice, or switching engine, sets the particle to match the voice's
  gender (female `ค่ะ`, male `ครับ`) in the unsaved draft. It can still be changed by hand.
- **Listen:** `POST /tts/preview` with `{engine, voice}` on `nano-api` returns a WAV of one fixed
  sentence in that voice. A Paxa sample costs about 0.1 credit; a Wayu sample is free. No other
  text can be sent. If the engine cannot be reached, the card says so.
- **Agent:** reads both voices and switches on **Save**, keeping the conversation, as it does for
  the engine today.
- **Wayu server:** `POST /v1/tts` takes an optional `voice` from the 12; without it, `WAYU_VOICE`.
- **Compose:** `api` gets `PAXA_API_KEY` and `WAYU_URL`. `api`, `web`, `agent` and `wayu-tts` are
  rebuilt.

## Not doing

- Designed (custom) Paxa voices, Paxa v1 regional voices, speed or speaking-style controls.

## Left to the builder

- The sample sentence, button states, and playing the sample on the chosen speaker where the
  browser allows it.

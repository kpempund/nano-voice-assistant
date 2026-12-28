# Voice Picker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pick Nano's voice on the Settings page, and listen to a sample before saving.

**Architecture:** Two new settings (`paxa_voice`, `wayu_voice`) flow from the page through `nano-api` to the agent, which rebuilds its TTS when the engine or its voice changes. The Wayu server takes the voice per request. `nano-api` gets one preview endpoint that speaks a fixed sentence.

**Tech Stack:** FastAPI, LiveKit Agents, React + Radix Select, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-voice-picker-design.md`

## Global Constraints

- Settings: `paxa_voice` (default `kaprao`), `wayu_voice` (default `f_young_warm`).
- 50 Paxa Flash v2 voices (26 female, 24 male), 12 Wayu voices; lists live in code.
- Particle follows the voice's gender in the unsaved draft: female `ค่ะ`, male `ครับ`.
- `POST /tts/preview` takes `{engine, voice}` only; no other text can be sent.
- Keys never reach logs, errors or the browser.

## Review Focus

- A stored voice that is no longer offered reads as the default, not as an error (Task 1).
- Preview with no key, or an engine that is down, gives a message and does not hang (Task 1).
- A cross-site POST that skips the CORS preflight must not spend credits (Task 1).
- Switching engine sets the particle from that engine's remembered voice (Task 4).
- Pressing Listen again while a sample loads must not start a second paid request (Task 4).

---

### Task 1: API settings and preview

**Files:**
- Create: `api/nano_api/voices.py`, `api/nano_api/routes/tts.py`, `api/tests/test_tts_preview.py`
- Modify: `api/nano_api/settings_store.py`, `api/nano_api/routes/settings.py`, `api/nano_api/config.py`, `api/nano_api/app.py`
- Test: `api/tests/test_settings.py`

**Interfaces:**
- Produces: `PAXA_VOICES: dict[str, str]` and `WAYU_VOICES: dict[str, str]` (voice id → `"f"` or `"m"`); settings keys `paxa_voice`, `wayu_voice`; `POST /tts/preview` `{"engine": "paxa"|"wayu", "voice": str}` → `audio/wav`; `ApiSettings.paxa_api_key` (repr=False), `ApiSettings.wayu_url` (default `http://127.0.0.1:8002`); `app.state.preview_transport: httpx.AsyncBaseTransport | None` for tests.

- [ ] **Step 1: Write the failing tests** — in `test_settings.py`: defaults of both keys; a chosen voice persists; `{"paxa_voice": "f_young_warm"}`, `{"wayu_voice": "kaprao"}`, `""`, `None` are 422; a stored `'"gone"'` reads as default. In `test_tts_preview.py` with `httpx.MockTransport`:
  - Paxa: request goes to `https://api.paxalabs.com/v1/tts` with `Authorization: Bearer pxa_test` and JSON `{"text": "สวัสดีค่ะ นี่คือเสียงของนาโนค่ะ", "voice": "nomyen", "model": "paxa-tts-flash-v2", "format": "wav"}`; reply is the upstream bytes, `audio/wav`.
  - Wayu: request `{"text": "สวัสดีครับ นี่คือเสียงของนาโนครับ", "voice": "m_mid_warm"}`; reply is a WAV, 24000 Hz mono 16-bit, holding the PCM.
  - No key → 503, detail `PAXA_API_KEY is not set`; upstream 402 `{"title": "insufficient_credits"}` → 502, detail contains `insufficient_credits` and not `pxa_test`; `httpx.ConnectError` → 502; unknown voice, unknown engine, extra field `text` → 422; `Content-Type: text/plain` → no upstream call.
- [ ] **Step 2: Run** `cd api; uv run pytest tests/test_settings.py tests/test_tts_preview.py -q` — expected: FAIL.
- [ ] **Step 3: Implement.** `voices.py` holds both dicts; `CHOICES["paxa_voice"] = tuple(PAXA_VOICES)`, same for Wayu. The route uses `httpx.AsyncClient(transport=app.state.preview_transport, timeout=20)` and `wave` to wrap Wayu's PCM.
- [ ] **Step 4: Run** `uv run pytest -q` in `api` — expected: all pass.
- [ ] **Step 5: Commit** `feat(api): voice settings and a voice preview`

### Task 2: Wayu server takes the voice

**Files:**
- Modify: `services/wayu-tts/serve.py`, `services/wayu-tts/README.md`
- Test: `services/wayu-tts/test_server.py`

**Interfaces:**
- Produces: `POST /v1/tts {"text": str, "voice"?: str}`; `serve.VOICES: tuple[str, ...]`; `Synthesize = Callable[[str, str | None], np.ndarray]` (None → `WAYU_VOICE`).

- [ ] **Step 1: Write the failing tests** — `FakeModel.__call__(text, voice)` records pairs; `{"text": "ก", "voice": "m_mid_warm"}` reaches the model; no voice reaches it as `None`; `{"voice": "kaprao"}` is 422 with no model call.
- [ ] **Step 2: Run** `uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/wayu-tts -q` — expected: FAIL.
- [ ] **Step 3: Implement**; the startup warm-up call passes `None`.
- [ ] **Step 4: Run** the same command — expected: all pass.
- [ ] **Step 5: Commit** `feat(wayu-tts): choose the voice per request`

### Task 3: Agent speaks with the chosen voice

**Files:**
- Modify: `agent/nano/api_client.py`, `agent/nano/providers/tts_switch.py`, `agent/nano/providers/paxa.py`, `agent/nano/tts/wayu.py`
- Test: `agent/tests/test_tts_switch.py`, `agent/tests/test_wayu_tts.py`

**Interfaces:**
- Consumes: settings keys from Task 1; Wayu body from Task 2.
- Produces: `UserSettings.paxa_voice: str = "kaprao"`, `wayu_voice: str = "f_young_warm"`; `make_tts(settings, *, voice: str = VOICE, on_first_audio=None)`; `WayuTTS(*, url, voice: str = "f_young_warm", on_first_audio=None)`.

- [ ] **Step 1: Write the failing tests** — `build_tts` gives `PaxaTTS._voice == "nomyen"` and `WayuTTS._voice == "m_mid_warm"` for those settings; `SwitchableTTS.switch` rebuilds when the current engine's voice changes, and not when only the other engine's voice changes; `fetch_user_settings` reads both keys; the Wayu request body is `{"text": "สวัสดีครับ", "voice": "m_mid_warm"}`.
- [ ] **Step 2: Run** `cd agent; uv run pytest tests/test_tts_switch.py tests/test_wayu_tts.py -q` — expected: FAIL.
- [ ] **Step 3: Implement**; `SwitchableTTS` compares `(engine, that engine's voice)`.
- [ ] **Step 4: Run** `uv run pytest -q` in `agent` — expected: all pass.
- [ ] **Step 5: Commit** `feat(agent): speak with the chosen voice`

### Task 4: Settings page

**Files:**
- Create: `web/src/components/settings/voices.ts`, `web/src/components/settings/VoicePreview.tsx`
- Modify: `web/src/components/settings/VoiceCard.tsx`, `web/src/pages/SettingsPage.tsx`, `web/src/api/types.ts`, `web/src/api/client.ts`
- Test: `web/src/pages/SettingsPage.test.tsx`

**Interfaces:**
- Consumes: settings keys and `/tts/preview` from Task 1.
- Produces: `VOICES: Record<Settings["tts_provider"], { id: string; name: string; gender: "f" | "m" }[]>`; `voiceKey(engine): "paxa_voice" | "wayu_voice"`; `particleFor(engine, voice): Settings["particle"]`; `api.previewVoice(engine, voice): Promise<Blob>` (25 s timeout, `ApiError` on failure).

- [ ] **Step 1: Write the failing tests**
  - Choosing voice `Nom Yen` saves `{paxa_voice: "nomyen", particle: "ค่ะ"}`.
  - With `wayu_voice: "m_mid_warm"`, picking engine Wayu saves `{tts_provider: "wayu"}` and keeps particle `ครับ`; with the default female Wayu voice it saves `particle: "ค่ะ"` too.
  - The particle can be set back by hand after choosing a voice.
  - The Persona card shows the chosen voice's name.
  - Listen calls `previewVoice("paxa", "kaprao")` once, stays disabled while pending, and shows the error's detail when it fails.
- [ ] **Step 2: Run** `cd web; pnpm test SettingsPage` — expected: FAIL.
- [ ] **Step 3: Implement.** The Voice select groups `Female` / `Male` with `SelectGroup` + `SelectLabel`. `VoicePreview` plays the blob with `new Audio(url)`, uses `setSinkId(readPref("nano.audiooutput"))` when the browser has it, and stops the previous sample first.
- [ ] **Step 4: Run** `pnpm test`, `pnpm build`, `pnpm lint` (if the script exists) — expected: all pass.
- [ ] **Step 5: Commit** `feat(web): choose and hear Nano's voice on Settings`

### Task 5: Compose, docs, live check

**Files:**
- Modify: `infra/docker-compose.yml`, `README.md`, `docs/design.md`

- [ ] **Step 1:** `api` gets `PAXA_API_KEY=${PAXA_API_KEY:-}` and `WAYU_URL=http://wayu-tts:8002`. Docs say where the voice is chosen.
- [ ] **Step 2: Run** `docker compose --env-file .env -f infra/docker-compose.yml up -d --build --no-deps api web agent wayu-tts` — expected: four containers running, `wayu-tts` healthy.
- [ ] **Step 3: Verify live** — `POST http://127.0.0.1:8080/tts/preview` once per engine returns a WAV; `GET /settings` shows both keys; the agent logs no error on start.
- [ ] **Step 4: Commit** `feat(infra): the api can play voice samples`

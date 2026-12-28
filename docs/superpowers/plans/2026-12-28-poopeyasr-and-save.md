# PoopeyASR and Save Button Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let Settings choose PoopeyASR as the speech recognizer, and add a Save button whose changes the running agent uses at once.

**Architecture:** The `asr` service holds both models and the agent names one per utterance in `session.update`. The Settings page keeps a draft; Save writes it to nano-api, then calls the agent RPC `apply_settings`, which re-reads the settings without clearing the conversation.

**Tech Stack:** Python (FastAPI, LiveKit Agents, `paxa-poopeyasr`), React + TanStack Query, vitest, pytest, Docker compose.

**Spec:** `docs/superpowers/specs/2026-12-28-poopeyasr-and-save-design.md`

## Global Constraints

- Package `paxa-poopeyasr==0.3.0`; weights `paxalabs/paxa-poopeyasr-50m` at revision `8663a4bceb31ca0c7993a786dd1ea7fbb418c220`, files `config.json` and `model.safetensors`.
- Setting values: `stt_provider` is `typhoon` (default) or `poopeyasr`; `stt_boost` is at most 50 words of 1–50 characters.
- Credit "Paxa PoopeyASR by Paxa Labs" (CC BY-SA 4.0) in `services/asr/README.md`.
- No token is written to the repo or `.env`.
- Web UI copy is English.
- Tests: `uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/asr`; `uv run pytest` in `api/` and `agent/`; `pnpm --dir web test` and `typecheck`.

## Review Focus

- Save while Nano is thinking or speaking: the reply is not cut off; the switch happens after it (Task 4).
- PoopeyASR cannot load (empty volume, no token): the service still starts, Typhoon works, PoopeyASR answers `model_unavailable` (Task 1).
- Boost box with blank lines, extra spaces or too many words: blanks are dropped, limits shown before Save (Task 5).
- Save with no agent connected: settings are stored and the message says they apply on connect (Task 5).
- An utterance over 30 s on PoopeyASR: the whole of it is transcribed (checked on the real model, Task 6).

---

### Task 1: ASR service serves two models

**Files:**
- Modify: `services/asr/serve.py`, `services/asr/test_server.py`, `services/asr/Dockerfile`, `services/asr/README.md`, `infra/docker-compose.yml`, `.env.example`

**Interfaces:**
- Produces: wire protocol `session.update` with `session.audio.input.transcription = {"model": "typhoon" | "poopeyasr", "boost": [str, ...]}`; default `typhoon`; error codes `model_unavailable`, `unknown_model`.
- `Transcribe = Callable[[np.ndarray, list[str]], str]`; `create_app(models: Mapping[str, Transcribe])`.

- [ ] **Step 1: Write the failing tests** — adapt `FakeModel.__call__(self, samples, boost)` (record `self.boosts`), `connect` to pass `{"typhoon": model, ...}`, and add:

```python
def update(**transcription) -> dict:
    return {"type": "session.update", "session": {"audio": {"input": {
        "format": {"type": "audio/pcm", "rate": 16000}, "transcription": transcription}}}}

def test_the_session_picks_the_model_and_its_boost_words():
    typhoon, poopey = FakeModel("a"), FakeModel("b")
    with connect(typhoon, poopeyasr=poopey) as ws:
        ws.receive_json()
        ws.send_json(update(model="poopeyasr", boost=["ภูมิ", "spotify"]))
        assert ws.receive_json()["type"] == "session.updated"
        ws.send_json(append(100, 3200))
        assert commit(ws)["transcript"] == "b"
    assert typhoon.calls == [] and poopey.boosts == [["ภูมิ", "spotify"]]

def test_a_model_that_did_not_load_is_refused_and_not_replaced():
    typhoon = FakeModel("a")
    with connect(typhoon) as ws:
        ws.receive_json()
        ws.send_json(update(model="poopeyasr"))
        assert ws.receive_json()["error"]["code"] == "model_unavailable"
        ws.send_json(append(100, 3200))
        assert commit(ws)["error"]["code"] == "model_unavailable"
    assert typhoon.calls == []

def test_an_unknown_model_is_refused():   # update(model="whisper") -> code "unknown_model"
def test_boost_that_is_not_a_list_of_strings_is_refused():   # update(model="typhoon", boost="x") -> "invalid_boost"
```

`test_health` expects `{"ok": True, "service": "asr", "models": ["typhoon"]}`.

- [ ] **Step 2:** run the service tests — new ones FAIL.
- [ ] **Step 3: Implement.** Per connection keep `model` and `boost`; look the model up at commit. Add `load_poopeyasr() -> Transcribe`: `snapshot_download(..., local_files_only=True)`, falling back to a download; `poopeyasr.load(path)`; `transcribe(samples, boost=boost or None)["text"]`. In `__main__` load Typhoon, then PoopeyASR inside `try/except Exception` that logs and leaves it out; warm each with 2 s of silence. Typhoon's `transcribe` ignores `boost`.
- [ ] **Step 4:** tests PASS.
- [ ] **Step 5:** Dockerfile: `RUN pip install --no-cache-dir "paxa-poopeyasr==0.3.0"` after the existing pip lines. Compose `asr.environment`: `HF_TOKEN=${HF_TOKEN:-}`. `.env.example`: commented `HF_TOKEN=` (only for the first download of PoopeyASR). README: both models, the protocol field, the credit, how to get access.
- [ ] **Step 6: Commit** `feat(asr): serve PoopeyASR next to Typhoon`.

### Task 2: API settings

**Files:**
- Modify: `api/nano_api/settings_store.py`, `api/nano_api/routes/settings.py`
- Test: `api/tests/test_settings.py`

**Interfaces:**
- Produces: `GET/PUT /settings` carry `stt_provider: str` and `stt_boost: list[str]` (default `[]`).

- [ ] **Step 1: Failing tests**

```python
def test_speech_recognition_settings(client):
    assert client.get("/settings").json()["stt_provider"] == "typhoon"
    resp = client.put("/settings", json={"stt_provider": "poopeyasr", "stt_boost": ["ภูมิ", "spotify"]})
    assert resp.json()["stt_provider"] == "poopeyasr"
    assert resp.json()["stt_boost"] == ["ภูมิ", "spotify"]

@pytest.mark.parametrize("bad", [
    {"stt_provider": "whisper"}, {"stt_boost": "ภูมิ"}, {"stt_boost": [""]}, {"stt_boost": [" "]},
    {"stt_boost": ["x" * 51]}, {"stt_boost": ["a"] * 51}, {"stt_boost": [1]}, {"stt_boost": None},
])
def test_bad_speech_recognition_settings_are_refused(client, bad):
    assert client.put("/settings", json=bad).status_code == 422
```

- [ ] **Step 2:** FAIL. **Step 3:** add the two keys to `DEFAULTS`, `CHOICES["stt_provider"]`, a `validate_setting` branch for `stt_boost`, and the two `SettingsPatch` fields (`stt_boost` joins the `field_validator`). **Step 4:** `uv run pytest` in `api/` PASS.
- [ ] **Step 5: Commit** `feat(api): settings for the speech recognizer and its boost words`.

### Task 3: Agent speech recognizer follows the settings

**Files:**
- Rename: `agent/nano/stt/typhoon.py` -> `agent/nano/stt/asr.py`; `agent/tests/test_typhoon_stt.py` -> `agent/tests/test_asr_stt.py`
- Modify: `agent/nano/api_client.py`, `agent/nano/main.py` (import), `agent/tests/test_api_client.py`

**Interfaces:**
- Consumes: Task 1 protocol, Task 2 keys.
- Produces: `AsrSTT(ws_url, model="typhoon", boost=(), sample_rate=16000, commit_timeout=3.0)`; `AsrSTT.configure(model: str, boost: Sequence[str]) -> None` (used from the next utterance); `.model` is `typhoon-asr-realtime` or `paxa-poopeyasr-50m`; `UserSettings.stt_provider: str = "typhoon"`, `UserSettings.stt_boost: tuple[str, ...] = ()`.

- [ ] **Step 1: Failing tests** — in `test_asr_stt.py`:

```python
async def test_the_chosen_model_and_boost_words_go_with_each_utterance():
    async with FakeTyphoonServer(final_transcript="ก") as srv:
        stt_ = AsrSTT(ws_url=srv.url)
        await run_utterances(stt_, [0.3])
        stt_.configure("poopeyasr", ["ภูมิ"])
        await run_utterances(stt_, [0.3])
    sent = [u["session"]["audio"]["input"]["transcription"] for u in srv.session_updates]
    assert sent == [{"model": "typhoon", "boost": []}, {"model": "poopeyasr", "boost": ["ภูมิ"]}]
    assert stt_.model == "paxa-poopeyasr-50m"
```

In `test_api_client.py`: `fetch_user_settings` reads `stt_provider` and `stt_boost` (a list becomes a tuple; a non-list keeps the fallback).

- [ ] **Step 2:** FAIL. **Step 3:** implement; error messages say "ASR", not "Typhoon ASR". **Step 4:** `uv run pytest` in `agent/` PASS.
- [ ] **Step 5: Commit** `feat(agent): pick the speech recognizer from the settings`.

### Task 4: Agent applies saved settings without a new session

**Files:**
- Modify: `agent/nano/turns.py`, `agent/nano/main.py`, `agent/nano/session_log.py`
- Test: `agent/tests/test_turns.py`, `agent/tests/test_session_log.py`

**Interfaces:**
- Consumes: `AsrSTT.configure`.
- Produces: RPC `apply_settings` -> `"ok"` (applied) or `"later"` (applies when the reply ends). `TurnController(..., on_apply_settings: Callable[[], Awaitable[None]] | None)`, `apply_settings() -> str`, `aclose()`. `SessionLog.set_config(config: dict)`.

- [ ] **Step 1: Failing tests** — give `FakeSession` `agent_state = "listening"` and `current_speech = None`; `make` records calls of `on_apply_settings` in `applied`:

```python
async def test_apply_settings_takes_effect_at_once_and_keeps_the_conversation(tmp_path):
    ...  # assert await controller.apply_settings() == "ok"; applied == [1]; session.chat_ctx_resets == 0

async def test_apply_settings_waits_for_the_reply_to_end(tmp_path):
    ...  # agent_state="speaking": returns "later", applied == []; set "listening" and current_speech None,
         # let the loop run; applied == [1]

async def test_two_saves_during_one_reply_apply_once(tmp_path):
    ...  # both return "later"; applied == [1] afterwards

def test_set_config_rewrites_the_log(tmp_path):
    ...  # SessionLog(config={"llm": "a"}).set_config({"llm": "b"}) -> file has config == {"llm": "b"}
```

- [ ] **Step 2:** FAIL.
- [ ] **Step 3: Implement.** Busy means `agent_state in ("thinking", "speaking") or current_speech is not None`. When busy, start one task that polls with the injected `sleep(0.1)`, then applies; log its exception. An `asyncio.Lock` keeps it from overlapping `new_session`'s apply. In `main.py`: build `AsrSTT` from `user`; split `apply_user_choice(new_conversation: bool)` so the LLM is rebuilt only for a new conversation or when `(llm_provider, model, effort, instructions)` changed; always `active_tts.switch(user)` and `stt.configure(...)`; log config takes `stt.model` and is rewritten with `set_config` after an apply; register the RPC; `controller.aclose()` in shutdown.
- [ ] **Step 4:** `uv run pytest` in `agent/` PASS.
- [ ] **Step 5: Commit** `feat(agent): apply saved settings to the running session`.

### Task 5: Settings page with Save

**Files:**
- Create: `web/src/components/settings/SpeechCard.tsx`, `web/src/components/settings/draft.ts`, `web/src/components/settings/draft.test.ts`
- Modify: `web/src/pages/SettingsPage.tsx`, `SettingsPage.test.tsx`, `web/src/components/settings/{ModelCard,VoiceCard,ParticleField,PttKeyField,DisplayNameField}.tsx`, `web/src/api/types.ts`, `web/src/session/NanoSessionProvider.tsx` (export `useMaybeNano(): NanoContextValue | null`)

**Interfaces:**
- Consumes: Task 2 keys, Task 4 RPC.
- Produces: `draft.ts`: `editDraft(saved: Settings, draft: Partial<Settings>, patch: Partial<Settings>): Partial<Settings>` (merges `efforts` per model; drops keys equal to the saved value) and `draftError(draft: Partial<Settings>): string | null`. Each card takes `settings: Settings` (saved merged with draft) and `onChange(patch: Partial<Settings>): void`; no card calls `useUpdateSettings`.

- [ ] **Step 1: Failing tests.** `draft.test.ts`: reverting a value empties the draft; two effort changes keep both models; `draftError` for a 41-character name, a 51-character boost word and 51 words. `SettingsPage.test.tsx` (mock `useMaybeNano`, `sonner`), rewriting the save-on-change tests:

```tsx
test("nothing is sent until Save, then one request and apply_settings", ...)  // change particle + latency: update not called; click Save: update({particle:"ค่ะ", latency_overlay:true}), rpc("apply_settings","",5000)
test("Save is disabled with no change or an invalid one", ...)
test("without a connected agent the message says it applies on connect", ...)
test("boost words show only for PoopeyASR and drop blank lines", ...)        // " ภูมิ \n\n spotify " -> ["ภูมิ","spotify"]
test("a failed save keeps the draft and does not call the agent", ...)
```

Messages: `"Saved and in use now."`, `"Saved. Nano switches after this reply."`, `"Saved. Nano uses it when it connects."`, `"Saved, but Nano didn't take it. Press New session."`.

- [ ] **Step 2:** FAIL. **Step 3: Implement.** `SpeechCard`: Engine choice (`Typhoon (default)`, `PoopeyASR (Paxa Labs)`), and for PoopeyASR a "Boost words" textarea, one per line, hint "Names and terms to hear better. Words with digits are ignored." Save bar sticks to the bottom: "Unsaved changes" / "All changes saved" and the button. Remove the "Press New session" and "Used from the next session" lines. Devices card unchanged.
- [ ] **Step 4:** `pnpm --dir web test`, `typecheck`, `build` PASS.
- [ ] **Step 5: Commit** `feat(web): Save button on Settings, and the speech recognizer choice`.

### Task 6: Run it for real

**Files:**
- Create: `agent/spikes/s8_poopeyasr.py`, `docs/spikes/S8-poopeyasr.md`
- Modify: `README.md`, `docs/design.md` (D6, §5.2, §5.3.2 "New session applies it")

- [ ] **Step 1:** build the four changed images from this worktree; bring the stack up on the main checkout's `.env` and data: `docker compose -p infra --project-directory D:/Workspace/nano-voice-assistant/infra -f infra/docker-compose.yml up -d --no-build`.
- [ ] **Step 2:** `s8_poopeyasr.py` sends `p1.wav`–`p6.wav` and one clip over 30 s to both models over the WebSocket; records transcript, time, CER, and the effect of a boost word, on GPU and on CPU. Write the table to `S8-poopeyasr.md`.
- [ ] **Step 3:** in the browser, change the engine and particle, press Save, and check the agent log shows the switch and the next utterance uses it with the conversation kept.
- [ ] **Step 4:** update README and design.md; **commit** `docs: PoopeyASR results and the Save button`.

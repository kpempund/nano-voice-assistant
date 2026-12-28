# Desktop 2: Speech Recognition in Rust Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Thai speech recognition runs as a small Windows program on the CPU, with the same two models and text as today, and the `asr` container goes.

**Architecture:** `nano-asr` wraps the `typhoon-asr` library in the same WebSocket protocol as `services/asr/serve.py` on port 8000. The agent and the API do not change. The supervisor from plan 1 runs it.

**Tech Stack:** Rust, `typhoon-asr`, `axum` 0.7 (WebSocket), `tokio`.

**Spec:** [2026-12-28-desktop-app-design.md](../specs/2026-12-28-desktop-app-design.md) §8 · evidence: [S9](../../spikes/S9-desktop.md). Needs plan 1.

## Global Constraints

- `typhoon-asr = { git = "https://github.com/pongib/typhoon-asr-inference", rev = "3b1d21c5219dcd9a8fc72ff7c6e854a09e2d0c1b", default-features = false }`: the revision tested in S9. Commit `Cargo.lock`.
- Model `typhoon-ai/typhoon-asr-realtime`, revision `2c58a30ba9a3bf92d095a5df91bec6996f04c3a1`, exported to `data/models/typhoon-asr-realtime/` (not in git).
- Listens on `127.0.0.1:8000`. Never logs transcripts.
- PoopeyASR `paxalabs/paxa-poopeyasr-50m`, revision `8663a4bceb31ca0c7993a786dd1ea7fbb418c220`, files `config.json` and `model.safetensors`, copied from the `infra_asr-models` volume to `data/models/paxa-poopeyasr-50m/`. Gated, CC BY-SA 4.0: never committed. Without it the server runs with Typhoon alone.
- One model in memory at a time, as in `serve.py`; the last one used loads before the port opens and is remembered in `data/models/.last-model`.
- Event names, error codes and shapes are those of `services/asr/serve.py`; read it first.

## Review Focus

1. The model folder is missing or half-exported: exits with one clear sentence and the command to run. → Task 1
2. The key is released at once, or only silence is recorded: empty text, no crash. → Task 2
3. The engine panics on one utterance: that turn fails, the next works. → Task 2
4. A two-minute hold: finishes, and `/health` still answers meanwhile. → Task 2
5. Music or a game keeps the CPU busy while you speak. → Task 3

---

### Task 1: Export the models and load them

**Files:**
- Create: `services/asr-rs/{Cargo.toml,Cargo.lock,src/main.rs,src/engine.rs}`, `services/asr-rs/export-model.ps1`
- Modify: `.gitignore` (`services/asr-rs/target/`)

**Interfaces:**
- Produces: `trait Transcribe: Send + Sync { fn transcribe(&self, samples: &[f32], boost: &[String]) -> anyhow::Result<String>; }`; `struct Typhoon` (ignores `boost`) and `struct Poopey` (`PoopeyModel` with `word_boost`), each with `load(dir: &Path) -> anyhow::Result<Self>`; `struct Host`, which holds one loaded model, swaps on demand (drop first, then load) and implements `transcribe(name, samples, boost)`; `fn threads() -> usize`, the physical core count, at most 8.
- Produces: `nano-asr --models <dir> [--port 8000]`, where `<dir>` holds `typhoon-asr-realtime/` and `paxa-poopeyasr-50m/`.

- [ ] **Step 1: Write `export-model.ps1`.** It fetches `engine/tools/export_weights.py` at the pinned revision and runs it in the existing `infra-asr` image, with the `infra_asr-models` volume read-only and `--network none`, as `python /tools/export_weights.py <the .nemo in /models> /out/typhoon-asr-realtime`, with `/out` = `data/models`. It also copies the PoopeyASR files from the volume. It writes to a temporary folder and renames it when complete. If the image is gone, it says to build `services/asr` first.
- [ ] **Step 2:** Run it. Expected: `wrote 688 tensors, 115.4M params, 2048 pieces`, and a `model.safetensors` of 461,859,932 bytes.
- [ ] **Step 3: Failing test** in `engine.rs`: `Typhoon::load` on an empty temporary folder is an error whose text contains the folder and `export-model.ps1`.
- [ ] **Step 4:** Run `cargo test --manifest-path services/asr-rs/Cargo.toml`. Expected: does not compile. Implement with `pool::init(threads())` once and `Model::load`. Trim the text: the engine leaves a trailing space. Release profile: `lto = "fat"`, `codegen-units = 1`, `panic = "unwind"`.
- [ ] **Step 5:** Run the test. Expected: pass.
- [ ] **Step 6: Commit** `feat(asr): load Typhoon in Rust`

### Task 2: The same protocol

**Files:**
- Create: `services/asr-rs/src/server.rs`, `services/asr-rs/tests/protocol.rs`

**Interfaces:**
- Consumes: `Host`.
- Produces: `pub fn router(models: Vec<String>, engine: Arc<dyn Engine>) -> axum::Router`, where `Engine::transcribe(&self, model: &str, samples: &[f32], boost: &[String])` is what `Host` implements and tests fake.

- [ ] **Step 1: Failing tests** in `tests/protocol.rs`, with a fake engine over a real socket. Port every test of `services/asr/test_server.py` with the same values, and add:
  - an engine that panics → `error` with code `server_error`, and the next utterance on the same connection is transcribed;
  - an engine that sleeps 1 s → `/health` answers within 100 ms meanwhile;
  - a 120 s utterance sent in 200 ms pieces reaches the engine as one call of 1,920,000 samples;
  - two connections committing together → the engine never runs twice at once.
- [ ] **Step 2:** Run the tests. Expected: fail.
- [ ] **Step 3:** Implement. The engine runs in `spawn_blocking` behind one async mutex, wrapped in `catch_unwind`. Under 1,600 samples: empty transcript, engine not called. `/health` returns `{"ok":true,"service":"asr","models":[…]}`, and `session.created`, `unknown_model`, `invalid_boost` and `model_unavailable` are as in `serve.py`. Accept the `realtime` subprotocol. Before the port opens, transcribe 2 s of silence as warm-up. Log only the audio length and time, as `serve.py` does.
- [ ] **Step 4:** Run the tests. Expected: pass.
- [ ] **Step 5: Commit** `feat(asr): Rust server with the same protocol`

### Task 3: Compare, then switch

**Files:**
- Create: `services/asr-rs/compare.py`, `services/asr-rs/README.md`
- Modify: `desktop/src-tauri/src/services.rs`, `infra/docker-compose.yml`, `docs/spikes/S9-desktop.md`, `docs/design.md` (D6, §5.2), `README.md`
- Test: `desktop/src-tauri/src/services.rs`

- [ ] **Step 1: Write `compare.py`** `<folder of wav> --a ws://127.0.0.1:8000/v1/realtime --b ws://127.0.0.1:8010/v1/realtime`: resamples to 16 kHz, takes `--model typhoon|poopeyasr`, sends each file three times to each server **in turn, never at the same time**, prints per file both texts, whether they are equal, both medians, and the overall medians.
- [ ] **Step 2: Ask the user for about 10 real recordings** in `agent/tests/fixtures/audio/human/` (git ignores it): app names, English words, a quiet voice.
- [ ] **Step 3:** Run it on the fixtures and the recordings, once idle and once with music and a video playing. Do it for both models, and once with a boost word. **Pass:** the same text on every file, and the overall median is not above the container's. A different text: show both to the user, who decides. Slower only under load: try 4 threads.
- [ ] **Step 4: Failing test:** `services(home)` contains `asr` with port 8000, started with `data/models` of the data home. Run, implement, run again. Expected: fail, then pass.
- [ ] **Step 5:** In compose, leave `asr` as it is: plan 3 follows at once, and Docker stays a complete alternative.
- [ ] **Step 6: Check by hand:** 10 turns through the desktop app. Expected: `asr_ms` in the session log is no higher than before.
- [ ] **Step 7:** Record the numbers in S9. **Commit** `feat(asr): run speech recognition without Docker`

**To undo:** start the container before Nano; the supervisor sees the port in use and leaves it alone.

**Later, not in this plan:** `typhoon-asr-edge` can take a list of words to listen for, such as your app names. It is slightly less accurate in general, so it needs its own comparison.

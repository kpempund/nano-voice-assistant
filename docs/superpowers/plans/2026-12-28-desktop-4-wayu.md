# Desktop 4: Wayu Without Docker or PyTorch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Wayu voice runs as a Windows process on ONNX Runtime, so Nano needs no Docker at all.

**Architecture:** The model is exported once to ONNX. The same HTTP server on port 8002 uses a new engine class that keeps `wayu_tts`'s Thai text-to-phoneme code and replaces only the PyTorch call. A measured gate decides between this and native PyTorch.

**Tech Stack:** Python 3.12 (`uv`), `onnxruntime-gpu[cuda,cudnn]` 1.32, `wayu_tts`, `tltk`, `misaki`.

**Spec:** [2026-12-28-desktop-app-design.md](../specs/2026-12-28-desktop-app-design.md) §9 · evidence: [S9](../../spikes/S9-desktop.md). Needs plan 3.

## Global Constraints

- Pins: `wayu-ai/wayu-paxa-tts-edge` revision `8196688df56a8d08ccfa186505343adff412ab6b`; `wayu-tts-inference@07ab898d516649313926f0b843b809a962f993ad` installed without its dependencies; `tltk==1.16`, `pythainlp==5.4.1`, `misaki==0.9.4` **without** the `en` extra, `num2words spacy phonemizer-fork espeakng-loader`, the `en_core_web_sm` 3.8.0 wheel.
- `torch` must not be in `uv.lock`.
- Voice settings stay: `f_young_warm`, speed 1.0, pause 0. Weights are CC-BY-NC-4.0: non-commercial, and never committed.
- API unchanged: `POST /v1/tts` with `text` and an optional `voice` (12 names) → mono PCM16, 24 kHz; `GET /health`.

## Review Focus

1. No NVIDIA driver, or the GPU is full: a clear error at start, never a silent fall back to the CPU, which takes about a second a sentence. → Task 2
2. Text with nothing to say, such as an emoji: 0.1 s of silence, as now. → Task 2
3. A clause with numbers, English and Thai together sounds as before. → Task 3
4. Text longer than the model's limit is split, not cut. → Task 2
5. The first reply after start is not slow. → Task 3

---

### Task 1: Export

**Files:**
- Create: `services/wayu-tts/export_onnx.py`, `services/wayu-tts/export-model.ps1`

**Interfaces:**
- Produces: `data/models/wayu/` with `wayu.onnx` (inputs `input_ids` int64 [1, n], `style` float32 [1, 256], `speed` float32 [1]; outputs `audio`, `duration`), `config.json`, `voices/<name>.npy` (float32, [buckets, 1, 256]) for all 12 voices, `cases.npz` (inputs and PyTorch durations for the five S9 sentences).

- [ ] **Step 1: Write the export,** run in the existing `infra-wayu-tts` image with the volume read-only: load `KModel(..., disable_complex=True).eval()`, wrap it in `kokoro.model.KModelForONNX`, call `torch.onnx.export` with opset 17, `dynamo=False`, dynamic axes `input_ids:1`, `audio:0`, `duration:0`. Token ids are `[0, *encode(phonemes), 0]`. Write to a temporary folder and rename it when complete.
- [ ] **Step 2:** The script then runs ONNX on the CPU against PyTorch for the five sentences and exits 1 unless the durations are equal and the waveform correlation is above 0.99. Run it. Expected: five lines, 0.996 or higher, exit 0.
- [ ] **Step 3: Commit** `feat(wayu): export to ONNX`

### Task 2: The engine

**Files:**
- Create: `services/wayu-tts/{pyproject.toml,uv.lock,engine.py,test_engine.py}`
- Modify: `services/wayu-tts/serve.py` (`load_model`, and host from `WAYU_HOST`, default `127.0.0.1`), `services/wayu-tts/Dockerfile` (`ENV WAYU_HOST=0.0.0.0`)

**Interfaces:**
- Produces: `class OnnxThaiTTS(wayu_tts.tts.ThaiTTS)` with `from_folder(folder: Path, *, providers: list) -> OnnxThaiTTS`, overriding only `load_voice` (styles as a NumPy array) and `_synthesize` (runs the session). Call it with `seed=None`: a seed makes the parent import torch.
- Produces: `class GpuUnavailable(RuntimeError)`.

- [ ] **Step 1: Failing tests** in `test_engine.py`. The first two use a fake session and need no model files:
  - importing `engine` and phonemizing `"เปิด Google Calendar แล้วดูตารางสัปดาห์หน้า"` leaves `"torch" not in sys.modules`;
  - a text over the token limit gives several session calls, each within the limit, joined in order;
  - marked `model`: the five sentences produce exactly the `input_ids` in `cases.npz`, and the durations stored with them;
  - if the session's providers lack `CUDAExecutionProvider`, `from_folder` raises `GpuUnavailable`.
- [ ] **Step 2:** Run `uv run --project services/wayu-tts pytest services/wayu-tts -q` and again with `-m model`. Expected: fail.
- [ ] **Step 3:** Implement. Call `onnxruntime.preload_dlls(directory="")` before creating the session. Keep the default `EXHAUSTIVE` convolution search. `serve.py` keeps the PyTorch path when `WAYU_ENGINE=torch`, for the container and the fallback.
- [ ] **Step 4:** Run both, and the existing server tests. Expected: pass.
- [ ] **Step 5: Commit** `feat(wayu): ONNX engine`

### Task 3: Decide with numbers and ears

**Files:** Create: `services/wayu-tts/compare.py`. Modify: `docs/spikes/S9-desktop.md`

- [ ] **Step 1: Write `compare.py`:** 30 different reply-like Thai sentences of 10–80 characters, some with numbers and English. After the servers' own warm-up, send each sentence **once** to the container (8002) and once to the new server (8012), in turn, never at the same time. Print both medians, both 90th percentiles, and the first request's time. Save five pairs as WAV files with neutral names.
- [ ] **Step 2:** Run it three times, restarting the new server each time. **Pass:** its median is at most 50 ms above the container's.
- [ ] **Step 3: If it fails,** try in this order and measure after each: warm up with about 20 sentences of increasing length before the port opens; then `cudnn_conv1d_pad_to_nc1d`. Still failing: use the fallback, the same server with `WAYU_ENGINE=torch` in its own `uv` environment with CUDA PyTorch, and say so in S9.
- [ ] **Step 4: Ask the user to listen** to the five pairs without saying which is which. A heard difference blocks the switch.
- [ ] **Step 5: Commit** `docs(spike): Wayu on ONNX against PyTorch`

### Task 4: Switch and say goodbye to Docker

**Files:** Modify: `desktop/src-tauri/src/{services.rs,lib.rs}`, `infra/setup-native.ps1`, `README.md`, `docs/design.md` (D5, D8, §4), `services/wayu-tts/README.md`

- [ ] **Step 1: Failing test:** `services(home)` contains `wayu-tts` on port 8002 with the four `WAYU_*` values from `infra/docker-compose.yml`; it is wanted only when the saved `tts_provider` is `wayu` (read from `GET /settings` by the page, sent with command `use_local_voice(on: bool)`), or while the Settings draft shows Wayu; the API's "Wayu is not running" message no longer tells you to run Docker. Run, implement, run again. Expected: fail, then pass. The check for old containers from plan 3 stays and now covers `infra-wayu-tts-1`.
- [ ] **Step 2:** `setup-native.ps1` also syncs `services/wayu-tts` and exports the model if it is missing.
- [ ] **Step 3: Check by hand** with Docker Desktop closed: reboot, 20 turns with Wayu, a PC task, sleep and wake. Expected: median `total_ms` not higher than on Docker by more than 100 ms. Record it with VRAM and memory.
- [ ] **Step 4:** Build the installer again and install it.
- [ ] **Step 5: Commit** `feat(desktop): Nano without Docker`
- [ ] **Step 6: Offer the clean-up, do not do it.** Tell the user the images take about 50 GB, that the exports need `infra-asr` and `infra-wayu-tts` (keep `data/models` backed up before removing them), and give the commands. Removing them is the user's call.

# Nano Spike Phase (S1–S5) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Answer the five open questions in design §13 (S1–S5) with measured results. Along the way, build the reusable pieces they need: a scaffold, the TokenMe providers, a Thai TTS splitter, the Typhoon ASR container, the Typhoon STT plugin, a minimal push-to-talk agent, and an MCP client that handles elicitation.

**Architecture:**
- Production code lives in the `agent/nano/` package and is TDD'd.
- Measurement scripts live in `agent/spikes/` (not shipped). Each script prints a results table, which goes into `docs/spikes/S<n>-*.md`.
- Docker infrastructure (Typhoon ASR, livekit-server) lives in `infra/docker-compose.yml`. The agent and the spike scripts run on the Windows host with `uv`.

**Tech Stack:** Python 3.12, uv, livekit-agents 1.9 (`openai`, `mcp` extras), mcp SDK 2.x, pythainlp, websockets, pytest + pytest-asyncio, Docker Desktop (WSL2 + NVIDIA GPU), NeMo (pinned), Typhoon ASR streaming.

**Spec:** `docs/design.md` (decisions D1–D21; spikes in §13). Read §5, §6.2, §7 and §13 before starting.

## Global Constraints

- Python `3.12`. Use `livekit-agents[openai,mcp]~=1.9.1` (pulls `mcp>=2.2,<3`). Agent dependencies go in `agent/pyproject.toml`, managed with `uv`.
- TokenMe base URL: `https://api.tokenme.limited/api/v1`. API key from env `TOKENME_API_KEY`.
- Every TokenMe request sends the header `User-Agent: nano-voice-assistant/0.1.0`. TokenMe's firewall rejects the SDK default.
- LLM model `deepseek-ai/deepseek-v4.1-flash-1017`. TTS model `paxa/paxa-tts-flash-v2`, voice `kaprao`, `response_format="pcm"`, `sample_rate=24000`.
- Typhoon upstream: `https://github.com/warit-s/typhoon-asr-streaming`, pinned to commit `96d786b3c7414a265e641e968485a81ce3d58188`. NeMo pinned to commit `907edfd`. torch `2.6.0+cu124`.
- ASR session: model `typhoon-asr-streaming-115m`, `latency_ms=480`, input `audio/pcm` at rate `16000`. WS URL default `ws://localhost:8000/v1/realtime`, subprotocol `realtime`.
- The upstream ASR server **does not reset on `commit`**: one WebSocket connection per user utterance. It allows one active stream per worker; a second connection gets error code `server_busy`.
- livekit-server runs in `--dev` mode (keys `devkey` / `secret`), bound to localhost: ports `7880` (tcp), `7881` (tcp), `7882` (udp).
- Thai splitter: min chunk `12` chars, max chunk `80` chars.
- The pending-action and elicitation expiry is `60` seconds.
- Secrets live only in `.env` and `secrets/`, both gitignored. Never log access tokens. Never `git add` `.agents/ .claude/ .codex/ .cursor/ .gemini/ .vscode/ .mcp.json opencode.json skills-lock.json`; stage explicit paths only.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A PTT tap with no speech:** the user presses and releases immediately. Expected: no reply, no error, no hanging connection. Pinned in Task 7 (`test_empty_commit_emits_no_final`, `test_flush_without_audio_opens_no_connection`) and Task 8 (`test_empty_turn_stops_response`).
2. **The ASR service is down or busy:** the container is stopped, or a stale stream holds the single worker. Expected: the STT fails fast with a LiveKit API error instead of hanging the turn. Pinned in Task 7 (`test_server_busy_raises_api_error`, `test_unreachable_server_raises_connection_error`).
3. **A run-on Thai reply with no spaces or punctuation.** Expected: it is still chunked at ≤ 80 chars on word boundaries, and no text is lost. Pinned in Task 5 (`test_hard_cap_on_run_on_text`).
4. **English words, times and email addresses inside a Thai reply.** Expected: they are never split mid-token, so "Design review", "14.00" and "boss@example.com" reach TTS intact. Pinned in Task 5 (`test_keeps_english_and_numbers_intact`).
5. **An elicitation the user declines or never answers.** Expected: the MCP tool reports not-executed, and an unanswered elicitation cancels at the timeout. Pinned in Task 9 (`test_decline_does_not_run`, `test_handler_timeout_cancels`).

---

### Task 1: Monorepo scaffold and settings

**Files:**
- Create: `.gitignore`, `.env.example`, `agent/pyproject.toml`, `agent/nano/__init__.py`, `agent/nano/config.py`, `agent/spikes/__init__.py`, `agent/tests/__init__.py`, `agent/tests/test_config.py`, `docs/spikes/README.md`
- Commit (existing): `docs/design.md`, `docs/superpowers/plans/2026-12-06-spike-phase.md`

**Interfaces:**
- Produces: `nano.config.Settings` (frozen dataclass) with fields `tokenme_api_key: str`, `tokenme_base_url: str = "https://api.tokenme.limited/api/v1"`, `user_agent: str = "nano-voice-assistant/0.1.0"`, `livekit_url: str = "ws://localhost:7880"`, `livekit_api_key: str = "devkey"`, `livekit_api_secret: str = "secret"`, `asr_ws_url: str = "ws://localhost:8000/v1/realtime"`, `asr_latency_ms: int = 480`. Also `nano.config.load_settings(env: Mapping[str, str] | None = None) -> Settings`; when `env` is None it loads the repo-root `.env` via python-dotenv and then reads `os.environ`. Raises `nano.config.ConfigError` naming the missing key.

- [ ] **Step 1: Create the initial commit on `master`, then branch.**
  - Write `.gitignore` with: `.env`, `secrets/`, `__pycache__/`, `.venv/`, `.pytest_cache/`, `node_modules/`, `data/`, `agent/tests/fixtures/audio/human/`, `*.local.json`.
  - `git add .gitignore docs/design.md docs/superpowers/plans/2026-12-06-spike-phase.md`
  - `git commit -m "docs: add design doc and spike-phase plan"`
  - `git checkout -b spike-phase`
  - Expected: `git log --oneline` shows 1 commit and `git branch --show-current` prints `spike-phase`.

- [ ] **Step 2: Create `agent/pyproject.toml`.**
  - `requires-python = ">=3.12,<3.13"`, package `nano`.
  - Dependencies: `livekit-agents[openai,mcp]~=1.9.1`, `livekit-api`, `python-dotenv`, `pythainlp>=5.1`, `websockets>=13`, `numpy`.
  - Dependency groups: `dev = [pytest, pytest-asyncio, uvicorn]`, `spikes = [google-auth-oauthlib]`.
  - pytest `asyncio_mode = "auto"`.
  - Run `cd agent && uv sync --all-groups`. Expected: it resolves and creates `.venv`.

- [ ] **Step 3: Write the failing tests** in `agent/tests/test_config.py`.

```python
from nano.config import ConfigError, load_settings
import pytest

def test_load_settings_reads_env_with_defaults():
    s = load_settings({"TOKENME_API_KEY": "k"})
    assert s.tokenme_api_key == "k"
    assert s.tokenme_base_url == "https://api.tokenme.limited/api/v1"
    assert s.user_agent == "nano-voice-assistant/0.1.0"
    assert s.asr_ws_url == "ws://localhost:8000/v1/realtime"
    assert s.asr_latency_ms == 480
    assert (s.livekit_url, s.livekit_api_key, s.livekit_api_secret) == ("ws://localhost:7880", "devkey", "secret")

def test_env_overrides_defaults():
    s = load_settings({"TOKENME_API_KEY": "k", "ASR_WS_URL": "ws://asr:8000/v1/realtime", "ASR_LATENCY_MS": "80"})
    assert s.asr_ws_url == "ws://asr:8000/v1/realtime" and s.asr_latency_ms == 80

def test_missing_tokenme_key_raises():
    with pytest.raises(ConfigError, match="TOKENME_API_KEY"):
        load_settings({})
```

- [ ] **Step 4: Run the tests and confirm they fail.** `cd agent && uv run pytest tests/test_config.py -v`. Expected: FAIL with `ModuleNotFoundError: nano.config`.

- [ ] **Step 5: Implement `nano/config.py`.** Env names are the field names upper-cased (`TOKENME_API_KEY`, `TOKENME_BASE_URL`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `ASR_WS_URL`, `ASR_LATENCY_MS`).

- [ ] **Step 6: Run the tests and confirm they pass.** `uv run pytest tests/test_config.py -v`. Expected: 3 passed.

- [ ] **Step 7: Write `.env.example` and `docs/spikes/README.md`.**
  - `.env.example` lists every variable from design §12 with empty values. Add the spike-only `GOOGLE_CLIENT_SECRET_PATH=secrets/google_client_secret.json`.
  - `docs/spikes/README.md` has a table with columns `Spike | Question | Status | Result | Doc`, one row per S1–S5, Status `pending`.

- [ ] **Step 8: Commit.** `git add .env.example agent/pyproject.toml agent/uv.lock agent/nano agent/spikes agent/tests docs/spikes && git commit -m "chore: scaffold agent package and settings"`

---

### Task 2: TokenMe provider factories

**Files:**
- Create: `agent/nano/providers/__init__.py`, `agent/nano/providers/tokenme.py`, `agent/tests/test_tokenme.py`

**Interfaces:**
- Consumes: `Settings`, `load_settings` (Task 1).
- Produces:
  - `make_tokenme_client(settings: Settings) -> openai.AsyncOpenAI`
  - `make_llm(settings: Settings) -> livekit.plugins.openai.LLM`
  - `make_raw_tts(settings: Settings, *, response_format: str = "pcm", sample_rate: int = 24000) -> livekit.plugins.openai.TTS`
  - Constants `LLM_MODEL = "deepseek-ai/deepseek-v4.1-flash-1017"`, `TTS_MODEL = "paxa/paxa-tts-flash-v2"`, `TTS_VOICE = "kaprao"`.

- [ ] **Step 1: Write the failing tests.**

```python
from nano.config import load_settings
from nano.providers.tokenme import make_tokenme_client, make_llm, make_raw_tts

S = load_settings({"TOKENME_API_KEY": "k"})

def test_client_has_base_url_and_custom_user_agent():
    c = make_tokenme_client(S)
    assert str(c.base_url) == "https://api.tokenme.limited/api/v1/"
    assert c.default_headers["User-Agent"] == "nano-voice-assistant/0.1.0"

def test_llm_uses_deepseek_flash():
    assert make_llm(S).model == "deepseek-ai/deepseek-v4.1-flash-1017"

def test_raw_tts_is_paxa_pcm_24k():
    t = make_raw_tts(S)
    assert t.model == "paxa/paxa-tts-flash-v2" and t.sample_rate == 24000
```

- [ ] **Step 2: Run the tests and confirm they fail.** `uv run pytest tests/test_tokenme.py -v`. Expected: FAIL, import error.

- [ ] **Step 3: Implement `nano/providers/tokenme.py`.** One shared `AsyncOpenAI(base_url=…, api_key=…, default_headers={"User-Agent": settings.user_agent}, max_retries=0)`, passed as `client=` to `openai.LLM(model=LLM_MODEL, client=…)` and to `openai.TTS(model=TTS_MODEL, voice=TTS_VOICE, response_format=…, sample_rate=…, client=…)`.

- [ ] **Step 4: Run the tests and confirm they pass.** Expected: 3 passed.

- [ ] **Step 5: Commit.** `git commit -m "feat(agent): TokenMe LLM/TTS factories with custom User-Agent"`

---

### Task 3: Spike S2: Paxa TTS via TokenMe, plus Thai audio fixtures

**Files:**
- Create: `agent/spikes/common.py`, `agent/spikes/phrases.py`, `agent/spikes/s2_tts.py`, `agent/tests/test_spike_common.py`, `agent/tests/fixtures/audio/p1.wav` … `p6.wav` (generated), `docs/spikes/S2-tts.md`

**Interfaces:**
- Consumes: `make_tokenme_client` (Task 2).
- Produces (used by Tasks 4, 6, 8):
  - `spikes.common.cer(reference: str, hypothesis: str) -> float`: character error rate. Both strings are stripped of all whitespace, then Levenshtein distance is divided by `len(reference)`.
  - `spikes.common.write_wav(path: Path, pcm16: bytes, sample_rate: int) -> None` (mono).
  - `spikes.common.read_wav(path: Path) -> tuple[bytes, int]` (pcm16 mono bytes, rate).
  - `spikes.phrases.PHRASES: list[tuple[str, str]]`, exactly:
    - `("p1","พรุ่งนี้มีประชุมอะไรบ้าง")`
    - `("p2","ช่วยหาเวลาว่างวันศุกร์ช่วงบ่ายให้หน่อย")`
    - `("p3","นัดประชุมทีมวันจันทร์สิบโมงเช้า")`
    - `("p4","มีอีเมลจากพี่บอสเมื่อวานไหม")`
    - `("p5","ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุมเป็นบ่ายสามโมง")`
    - `("p6","เปิด Google Calendar แล้วดูตารางสัปดาห์หน้า")`
  - Fixture files `agent/tests/fixtures/audio/<id>.wav`.

- [ ] **Step 1: Write the failing tests** in `tests/test_spike_common.py`.

```python
from spikes.common import cer, write_wav, read_wav

def test_cer_identical_is_zero():
    assert cer("พรุ่งนี้มีประชุม", "พรุ่งนี้ มีประชุม ") == 0.0

def test_cer_one_substitution():
    assert cer("abcd", "abed") == 0.25

def test_wav_roundtrip(tmp_path):
    pcm = (b"\x01\x00\xff\x7f") * 100
    write_wav(tmp_path / "a.wav", pcm, 24000)
    assert read_wav(tmp_path / "a.wav") == (pcm, 24000)
```

- [ ] **Step 2: Run the tests and confirm they fail.** Then implement `common.py` with the stdlib `wave` module. Run again. Expected: 3 passed.

- [ ] **Step 3: Implement `spikes/s2_tts.py`** (run with `uv run python -m spikes.s2_tts`). It uses the raw `make_tokenme_client` and `client.audio.speech.with_streaming_response.create(model, voice="kaprao", input=text, …)`. For each phrase:
  1. Run `response_format="pcm"` 3× and record time to first byte (ms), total time (ms) and the response `content-type`.
  2. Run one request with `response_format="pcm", extra_body={"sample_rate": 16000}` and compare its byte length with the 24 kHz request. A ratio of 0.62–0.71 means sample_rate is passed through.
  3. Run one request with `extra_body={"language": "th"}`. Passes if there is no HTTP error.
  4. Run one request with `response_format="wav"` and save it as the fixture. If wav isn't accepted, decode the mp3 to pcm16 at 24 kHz with PyAV (`av`, installed with livekit-agents) and save that.

  Print a markdown table with columns: phrase, median TTFB, median total, content-type, pcm ok, sample_rate passthrough, language ok.

- [ ] **Step 4: Run the spike.** `uv run python -m spikes.s2_tts`. Expected: the table prints and `tests/fixtures/audio/p1.wav … p6.wav` exist (`ls tests/fixtures/audio`).

- [ ] **Step 5: Listen and record.**
  - Play `p6.wav`. Note in the doc whether "Google Calendar" sounds English and natural in `kaprao`.
  - Optional but valuable: record yourself saying p1–p5 as 16-bit mono wav into `tests/fixtures/audio/human/` (gitignored). Task 6 also measures on these.

- [ ] **Step 6: Write `docs/spikes/S2-tts.md`.**
  - The table and listening notes.
  - **Verdict** against the pass criterion "TTFB ≤ 400 ms, natural mixed reading".
  - The chosen `response_format`, and whether `sample_rate` and `language` pass through.
  - If pcm isn't returned, change the default `response_format` in `make_raw_tts` to the format that works and update its test.
  - Update the S2 row in `docs/spikes/README.md`.

- [ ] **Step 7: Commit.** `git add agent/spikes agent/tests/test_spike_common.py agent/tests/fixtures/audio/*.wav docs/spikes && git commit -m "spike(S2): measure Paxa TTS via TokenMe and generate Thai fixtures"`

---

### Task 4: Spike S3: DeepSeek V4.1 Flash tool calling and TTFT

**Files:**
- Create: `agent/spikes/s3_llm.py`, `docs/spikes/S3-llm.md`

**Interfaces:**
- Consumes: `make_tokenme_client` (Task 2).
- Produces: a recorded decision on how to disable thinking (an `extra_body` value, or "not needed"). Task 8 uses it in `make_llm` if needed.

- [ ] **Step 1: Implement `spikes/s3_llm.py`.**
  - **TOOLS:** 12 OpenAI-format function schemas named like Google's MCP tools, each with 1–4 string params and a one-line description:
    - `list_events(time_min, time_max)`, `search_events(query)`, `suggest_time(duration_minutes, time_min, time_max)`
    - `create_event(summary, start, end, attendees)`, `update_event(event_id, start, end)`, `delete_event(event_id)`
    - `search_threads(query)`, `get_thread(thread_id)`, `create_draft(to, subject, body)`, `reply(thread_id, body)`, `send_message(to, subject, body)`
    - `search_contacts(query)`
  - **System prompt:** the §5.3 persona rules, plus "Today is 2026-12-07 (Monday), timezone Asia/Bangkok" and "Before emailing or inviting anyone, look them up with search_contacts; never invent addresses."
  - **CASES** (ASR-style text → expected first tool):

| utterance | expected |
|---|---|
| พรุ่งนี้มีประชุมอะไรบ้าง | list_events |
| วันศุกร์บ่ายช่วยหาเวลาว่างหนึ่งชั่วโมงให้หน่อย | suggest_time |
| มีอีเมลจากพี่บอสเมื่อวานไหม | search_threads |
| ส่งอีเมลหาพี่บอสว่าขอเลื่อนประชุม | search_contacts |
| ยกเลิกนัดกินข้าวกับต้นวันพุธ | search_events |
| สร้างนัดประชุมทีมวันจันทร์สิบโมงถึงสิบเอ็ดโมง | create_event |
| เลื่อนประชุมสแตนด์อัพพรุ่งนี้เป็นสิบโมงครึ่ง | search_events |
| อ่านอีเมลล่าสุดจากจีเมลให้ฟังหน่อย | search_threads |
| ตอบกลับอีเมลของคุณสมชายว่ารับทราบครับ | search_threads |
| สวัสดีครับนาโน | (no tool) |

  - **Runs:** each case runs 3× with `stream=True` under three variants:
    - `base`: no extra body
    - `thinking_off_a`: `extra_body={"thinking": {"type": "disabled"}}`
    - `thinking_off_b`: `extra_body={"chat_template_kwargs": {"thinking": False}}`
  - **Per run, record:**
    - TTFT: ms to the first delta carrying `content` or `tool_calls`.
    - Whether any delta carried `reasoning_content`.
    - The first tool name.
    - HTTP errors. A variant that errors is marked unsupported.
  - **Print:** per-variant accuracy (correct/10, using the majority of 3 runs), median TTFT, reasoning seen (y/n), and the reply text for the no-tool case.

- [ ] **Step 2: Run.** `uv run python -m spikes.s3_llm`. Expected: the table prints for every variant that doesn't error.

- [ ] **Step 3: Write `docs/spikes/S3-llm.md`.**
  - The table and any wrong tool picks, with the model's choice.
  - **Verdict** against "≥ 9/10 correct, median TTFT ≤ 600 ms".
  - **Decision:** which `extra_body`, if any, Task 8 must pass. Check that the no-tool reply is short Thai ending in ครับ.
  - If it fails, list prompt or schema changes to try. Do not swap the LLM; that decision is the user's.
  - Update the README row.

- [ ] **Step 4: Commit.** `git commit -m "spike(S3): measure DeepSeek V4.1 Flash tool choice and TTFT"`

---

### Task 5: Thai-aware sentence tokenizer and the streaming TTS factory

**Files:**
- Create: `agent/nano/tts/__init__.py`, `agent/nano/tts/thai_tokenizer.py`, `agent/tests/test_thai_tokenizer.py`
- Modify: `agent/nano/providers/tokenme.py` (add `make_tts`), `agent/tests/test_tokenme.py`

**Interfaces:**
- Consumes: `make_raw_tts` (Task 2).
- Produces:
  - `split_thai_sentences(text: str, *, min_sentence_len: int = 12, max_sentence_len: int = 80) -> list[tuple[str, int, int]]`: (sentence, start, end) offsets, in the same shape as LiveKit's `tokenize.basic` splitters.
  - `ThaiSentenceTokenizer(tokenize.SentenceTokenizer)` with `__init__(self, *, min_sentence_len=12, max_sentence_len=80, stream_context_len=8)`, `tokenize(text, *, language=None) -> list[str]`, and `stream(*, language=None) -> tokenize.SentenceStream`, which returns `token_stream.BufferedSentenceStream(tokenizer=partial(split_thai_sentences, …), min_token_len=min_sentence_len, min_ctx_len=stream_context_len, max_token_len=max_sentence_len)`.
  - `make_tts(settings: Settings) -> livekit.agents.tts.StreamAdapter`, which wraps `make_raw_tts(settings)` with `sentence_tokenizer=ThaiSentenceTokenizer()`.

**Splitting rules:**
- A boundary is placed after `. ! ? ฯ …` or a newline when followed by whitespace or the end of text.
- A boundary is also placed at whitespace whose preceding non-space char is Thai (U+0E00–U+0E7F). Whitespace between Latin, digit or symbol chars is never a boundary.
- Pieces shorter than `min_sentence_len` merge forward into the next piece.
- A piece longer than `max_sentence_len` is cut at the last `pythainlp.tokenize.word_tokenize(engine="newmm")` boundary at or before the cap.
- The output's sentences, rejoined with their original whitespace, reproduce the input.

- [ ] **Step 1: Write the failing tests.**

```python
import asyncio
from pythainlp.tokenize import word_tokenize
from nano.tts.thai_tokenizer import split_thai_sentences, ThaiSentenceTokenizer

def texts(s): return [t for t, _, _ in split_thai_sentences(s)]

def test_splits_on_spaces_between_thai_clauses():
    assert texts("วันนี้มีประชุมสองนัดครับ นัดแรกสิบโมงครับ นัดที่สองบ่ายสองโมงครับ") == [
        "วันนี้มีประชุมสองนัดครับ", "นัดแรกสิบโมงครับ", "นัดที่สองบ่ายสองโมงครับ"]

def test_merges_short_fragments_forward():
    assert texts("ได้ครับ ส่งอีเมลเรียบร้อยแล้วครับ") == ["ได้ครับ ส่งอีเมลเรียบร้อยแล้วครับ"]

def test_hard_cap_on_run_on_text():
    text = "ผมตรวจสอบตารางนัดหมายของคุณในสัปดาห์หน้าแล้วพบว่ามีช่วงเวลาว่าง" * 4
    chunks = texts(text)
    assert all(len(c) <= 80 for c in chunks) and "".join(chunks) == text
    bounds, pos = set(), 0
    for w in word_tokenize(text, engine="newmm"):
        pos += len(w); bounds.add(pos)
    cut, acc = [], 0
    for c in chunks[:-1]:
        acc += len(c); cut.append(acc)
    assert all(b in bounds for b in cut)

def test_keeps_english_and_numbers_intact():
    s = "นัดถัดไปคือ Design review เวลา 14.00 น. ส่งไปที่ boss@example.com แล้วครับ"
    chunks = texts(s)
    for token in ("Design review", "14.00", "boss@example.com"):
        assert any(token in c for c in chunks)

async def test_stream_emits_first_clause_before_end_of_input():
    stream = ThaiSentenceTokenizer().stream()
    stream.push_text("วันนี้มีประชุมสองนัดครับ นัดแรกสิบโมง")
    first = await asyncio.wait_for(stream.__anext__(), timeout=1.0)
    assert first.token == "วันนี้มีประชุมสองนัดครับ"
    stream.end_input(); await stream.aclose()
```

  Add to `test_tokenme.py`:

```python
from livekit.agents import tts as lk_tts
from nano.providers.tokenme import make_tts

def test_make_tts_streams_via_thai_splitter():
    t = make_tts(S)
    assert isinstance(t, lk_tts.StreamAdapter) and t.capabilities.streaming
```

- [ ] **Step 2: Run the tests and confirm they fail.** `uv run pytest tests/test_thai_tokenizer.py tests/test_tokenme.py -v`. Expected: FAIL, import errors.

- [ ] **Step 3: Implement `split_thai_sentences`, `ThaiSentenceTokenizer` and `make_tts`.** Follow the splitting rules above. Model `ThaiSentenceTokenizer` on `livekit/agents/tokenize/blingfire.py`.

- [ ] **Step 4: Run the tests and confirm they pass.** Expected: all passed.

- [ ] **Step 5: Commit.** `git commit -m "feat(agent): Thai-aware sentence splitter and streaming TTS factory"`

---

### Task 6: Typhoon ASR container and Spike S4

**Files:**
- Create: `services/asr/Dockerfile`, `services/asr/README.md`, `infra/docker-compose.yml`, `agent/spikes/s4_asr.py`, `docs/spikes/S4-asr.md`

**Interfaces:**
- Consumes: `PHRASES`, `read_wav`, `cer` (Task 3); fixtures `tests/fixtures/audio/*.wav`.
- Produces:
  - Compose service `asr` at `ws://localhost:8000/v1/realtime` with health at `http://localhost:8000/health` returning `{"ok": true, "service": "typhoon-asr-realtime"}`.
  - Measured finalize latency and CER, which Task 7 uses for timeouts.

- [ ] **Step 1: Write `services/asr/Dockerfile`.**

```dockerfile
FROM pytorch/pytorch:2.6.0-cuda12.4-cudnn9-devel
ARG NEMO_SHA=907edfd
ARG TYPHOON_SHA=96d786b3c7414a265e641e968485a81ce3d58188
RUN apt-get update && apt-get install -y --no-install-recommends git build-essential libsndfile1 ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/NVIDIA/NeMo /opt/NeMo && cd /opt/NeMo && git checkout ${NEMO_SHA} \
    && pip install --no-cache-dir -e ".[asr]"
RUN pip install --no-cache-dir torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
RUN git clone https://github.com/warit-s/typhoon-asr-streaming /opt/typhoon && cd /opt/typhoon && git checkout ${TYPHOON_SHA}
RUN pip install --no-cache-dir "fastapi>=0.115.0" "uvicorn[standard]>=0.30.0" "soundfile>=0.12.1" "librosa>=0.10.0" \
    "omegaconf>=2.3.0" "huggingface_hub>=0.23.0" "pythainlp>=5.1.0" numpy tqdm
WORKDIR /opt/typhoon
ENV NEMO_ROOT=/opt/NeMo MODELS_DIR=/models TRITON_CACHE_DIR=/models/.triton HF_HOME=/models/.hf
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=60s CMD curl -fs http://localhost:8000/health || exit 1
CMD ["uvicorn", "server.realtime_asr_server:app", "--host", "0.0.0.0", "--port", "8000"]
```

  If the server fails on an import at startup, add that package, taking its version from upstream `requirements.txt` at the pinned SHA. Record each addition in `services/asr/README.md`.

- [ ] **Step 2: Write `infra/docker-compose.yml`.**
  - Service `asr`: `build: ../services/asr`, `ports: ["127.0.0.1:8000:8000"]`, `volumes: ["asr-models:/models"]`, and GPU access via `deploy.resources.reservations.devices: [{driver: nvidia, count: 1, capabilities: [gpu]}]`.
  - Declare the named volume `asr-models`.

- [ ] **Step 3: Build and start the service.** `docker compose -f infra/docker-compose.yml up -d --build asr`, then `curl -s localhost:8000/health`.
  - Expected: `{"ok":true,"service":"typhoon-asr-realtime"}`.
  - `docker compose -f infra/docker-compose.yml exec asr nvidia-smi` lists the RTX 4050.

- [ ] **Step 4: Implement `spikes/s4_asr.py`** (args: `--latency-ms {80,480,1040}` default 480, `--dir tests/fixtures/audio`). For each wav:
  1. Open `websockets.connect(url, subprotocols=["realtime"])` and wait for `session.created`.
  2. Send `{"type":"session.update","session":{"type":"transcription","audio":{"input":{"format":{"type":"audio/pcm","rate":16000}}},"typhoon":{"latency_ms":L}}}`.
  3. Resample to 16 kHz mono (`livekit.rtc.AudioResampler`) and send 20 ms `input_audio_buffer.append` frames (base64) at real-time pace.
  4. Record the time to the first `conversation.item.input_audio_transcription.delta`.
  5. Send `input_audio_buffer.commit` and time it until `conversation.item.input_audio_transcription.completed`.
  6. Record `transcript` and `cer(phrase_text, transcript)`.
  7. Close the connection.

  The first file runs twice, and its first run is a warm-up excluded from stats. The script also runs the `human/` directory when it exists. It prints a per-file table and medians.

- [ ] **Step 5: Run at all three latencies.** `uv run python -m spikes.s4_asr --latency-ms 480`, then the same with `80` and `1040`. Expected: 3 tables, with no `error` events.

- [ ] **Step 6: Write `docs/spikes/S4-asr.md`.**
  - The tables, GPU memory from `nvidia-smi` during a run, and any image build issues.
  - **Verdict** against "finalize ≤ 500 ms, usable transcripts" at 480.
  - The recommended `commit_timeout` for Task 7: p95 finalize × 2, minimum 2.0 s.
  - Whether to keep `latency_ms=480`.
  - Update the README row.

- [ ] **Step 7: Commit.** `git add services/asr infra/docker-compose.yml agent/spikes/s4_asr.py docs/spikes && git commit -m "spike(S4): Typhoon streaming ASR container and latency/CER measurements"`

---

### Task 7: Typhoon STT plugin for LiveKit

**Files:**
- Create: `agent/nano/stt/__init__.py`, `agent/nano/stt/typhoon.py`, `agent/tests/fakes/__init__.py`, `agent/tests/fakes/typhoon_server.py`, `agent/tests/test_typhoon_stt.py`

**Interfaces:**
- Consumes: the Typhoon WS protocol from Global Constraints, and the `commit_timeout` value from S4.
- Produces:
  - `TyphoonSTT(stt.STT)` with `__init__(self, *, ws_url: str, latency_ms: int = 480, sample_rate: int = 16000, commit_timeout: float = 3.0)` and capabilities `streaming=True, interim_results=True`.
  - `stream(*, language=NOT_GIVEN, conn_options=DEFAULT_API_CONNECT_OPTIONS) -> TyphoonRecognizeStream`.
  - `_recognize_impl(buffer, *, language, conn_options) -> stt.SpeechEvent`: sends every frame over one connection plus a commit, and returns `FINAL_TRANSCRIPT`.
  - Test fake `FakeTyphoonServer`, an async context manager. It has `url: str`; settings `final_transcript: str`, `interim_every: int = 5`, `busy: bool = False`; and records `connections: int`, `session_updates: list[dict]`, `audio_bytes: list[int]` (bytes appended per connection).

**Behaviour of `TyphoonRecognizeStream._run`:**
- **First audio frame of an utterance:**
  1. Connect (subprotocol `realtime`) and await `session.created`.
  2. Send `session.update` with the type `transcription`, rate and latency.
  3. Emit `START_OF_SPEECH`.
- **Each audio frame:** resample to `sample_rate` mono pcm16 and send `input_audio_buffer.append`.
- **A reader task:**
  - `…transcription.delta` → `INTERIM_TRANSCRIPT` with text = event `transcript`, language `"th"`.
  - `error` → raise `APIStatusError(message, status_code=-1, body=event)`.
- **A flush sentinel with an open utterance:**
  1. Send `input_audio_buffer.commit` and await `…transcription.completed` within `commit_timeout`. A timeout raises `APITimeoutError`.
  2. Emit `FINAL_TRANSCRIPT` only if `transcript.strip()`.
  3. Emit `END_OF_SPEECH` and close the WS.
- **A flush with no open utterance:** a no-op.
- **Connection failures** raise `APIConnectionError`.

- [ ] **Step 1: Write the fake server.** Use `websockets.serve` on `127.0.0.1:0`.
  - It sends `session.created` on connect.
  - It records `session.update` and decodes appends to count bytes.
  - Every `interim_every` appends it sends a delta with `transcript=final_transcript[:n]`.
  - On commit it sends `input_audio_buffer.committed` followed by `…completed` with `final_transcript`.
  - If `busy`, it answers the first append with `{"type":"error","error":{"code":"server_busy","message":"busy"}}`.

- [ ] **Step 2: Write the failing tests.** The helper `frames(seconds, rate=48000)` yields 10 ms `rtc.AudioFrame`s of silence. The helper `collect(stream)` gathers events until the stream ends. Inputs are pushed with `push_frame`, `flush` and `end_input`.

```python
from livekit.agents import APIConnectOptions, APIError, APIConnectionError
from livekit.agents.stt import SpeechEventType as T
NO_RETRY = APIConnectOptions(max_retry=0, timeout=2.0)

async def test_stream_emits_interim_then_final():
    async with FakeTyphoonServer(final_transcript="พรุ่งนี้มีประชุมไหม") as srv:
        evs = await run_utterances(TyphoonSTT(ws_url=srv.url), [0.5])
        types = [e.type for e in evs]
        assert types[0] == T.START_OF_SPEECH and T.INTERIM_TRANSCRIPT in types
        assert types[-2:] == [T.FINAL_TRANSCRIPT, T.END_OF_SPEECH]
        assert evs[-2].alternatives[0].text == "พรุ่งนี้มีประชุมไหม"
        upd = srv.session_updates[0]["session"]
        assert upd["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 16000}
        assert upd["typhoon"]["latency_ms"] == 480
        assert abs(srv.audio_bytes[0] - 16000 * 2 // 2) <= 16000 * 2 // 100  # 0.5 s ±10 ms

async def test_empty_commit_emits_no_final():
    async with FakeTyphoonServer(final_transcript="") as srv:
        types = [e.type for e in await run_utterances(TyphoonSTT(ws_url=srv.url), [0.2])]
        assert T.FINAL_TRANSCRIPT not in types and types[-1] == T.END_OF_SPEECH

async def test_each_utterance_uses_new_connection():
    async with FakeTyphoonServer(final_transcript="สวัสดีครับ") as srv:
        evs = await run_utterances(TyphoonSTT(ws_url=srv.url), [0.3, 0.3])
        assert srv.connections == 2
        assert sum(e.type == T.FINAL_TRANSCRIPT for e in evs) == 2

async def test_flush_without_audio_opens_no_connection():
    async with FakeTyphoonServer(final_transcript="x") as srv:
        await run_utterances(TyphoonSTT(ws_url=srv.url), [0.0])
        assert srv.connections == 0

async def test_server_busy_raises_api_error():
    async with FakeTyphoonServer(final_transcript="x", busy=True) as srv:
        with pytest.raises(APIError):
            await run_utterances(TyphoonSTT(ws_url=srv.url), [0.3], conn_options=NO_RETRY)

async def test_unreachable_server_raises_connection_error():
    with pytest.raises(APIConnectionError):
        await run_utterances(TyphoonSTT(ws_url="ws://127.0.0.1:9/v1/realtime"), [0.1], conn_options=NO_RETRY)
```

  `run_utterances(stt, durations, conn_options=None)` is a test helper. It opens one stream and, for each duration, pushes that much audio and then `flush()`. It then calls `end_input()` and returns every event. A duration of `0.0` pushes no frames.

- [ ] **Step 3: Run the tests and confirm they fail.** `uv run pytest tests/test_typhoon_stt.py -v`. Expected: FAIL, import error.

- [ ] **Step 4: Implement `nano/stt/typhoon.py`** following the behaviour above. Resample with `rtc.AudioResampler(input_rate=frame.sample_rate, output_rate=sample_rate, num_channels=1)`, rebuilt when the input rate changes.

- [ ] **Step 5: Run the tests and confirm they pass.** Expected: 6 passed.

- [ ] **Step 6: Test against the real container.** Add an opt-in test, `test_real_container_transcribes_fixture`, marked `@pytest.mark.integration` and skipped unless `ASR_WS_URL` is set. It streams `p1.wav` and asserts that `cer(p1_text, final) < 0.35`. Run `ASR_WS_URL=ws://localhost:8000/v1/realtime uv run pytest -m integration -v`. Expected: 1 passed.

- [ ] **Step 7: Commit.** `git commit -m "feat(agent): Typhoon streaming STT plugin over WebSocket"`

---

### Task 8: Minimal push-to-talk agent, livekit-server and Spike S5

**Files:**
- Create: `agent/nano/persona.py`, `agent/nano/metrics.py`, `agent/nano/main.py`, `agent/tests/test_persona.py`, `agent/tests/test_agent.py`, `agent/tests/test_metrics.py`, `agent/spikes/s5_ptt.py`, `docs/spikes/S5-ptt.md`
- Modify: `infra/docker-compose.yml` (add `livekit`), `agent/nano/providers/tokenme.py` (apply S3's `extra_body` if S3 required one)

**Interfaces:**
- Consumes: `load_settings`, `make_llm`, `make_tts`, `TyphoonSTT`.
- Produces:
  - `build_instructions(today: date, timezone: str = "Asia/Bangkok") -> str`
  - `NanoAgent(Agent)`, whose `on_user_turn_completed` raises `StopResponse` for empty text.
  - `TurnTimer` with `mark(name: Literal["release", "transcript", "first_audio"], t: float | None = None) -> None` and `summary() -> dict[str, int]` returning keys `asr_ms` (release→transcript) and `total_ms` (release→first_audio), with missing marks omitted.
  - RPC methods `start_turn`, `end_turn`, `cancel_turn` registered on the agent's local participant.

- [ ] **Step 1: Write the failing tests.**

```python
# test_persona.py
from datetime import date
from nano.persona import build_instructions
def test_instructions_pin_persona():
    s = build_instructions(date(2026, 12, 7))
    for must in ("นาโน", "ครับ", "Asia/Bangkok", "2026-12-07"):
        assert must in s

# test_metrics.py
from nano.metrics import TurnTimer
def test_turn_timer_summary():
    t = TurnTimer(); t.mark("release", 10.0); t.mark("transcript", 10.42); t.mark("first_audio", 11.3)
    assert t.summary() == {"asr_ms": 420, "total_ms": 1300}
def test_turn_timer_omits_missing():
    t = TurnTimer(); t.mark("release", 1.0)
    assert t.summary() == {}

# test_agent.py
import pytest
from livekit.agents.llm import ChatContext, ChatMessage, StopResponse
from nano.main import NanoAgent
async def test_empty_turn_stops_response():
    with pytest.raises(StopResponse):
        await NanoAgent().on_user_turn_completed(ChatContext.empty(), ChatMessage(role="user", content=[" "]))
async def test_non_empty_turn_proceeds():
    assert await NanoAgent().on_user_turn_completed(ChatContext.empty(), ChatMessage(role="user", content=["สวัสดีครับ"])) is None
```

- [ ] **Step 2: Run the tests and confirm they fail.** Then implement the pieces.
  - **`persona.py`:** the §5.3 rules in Thai/English prose:
    - Name นาโน, male, ends polite sentences with ครับ, replies in 1–3 short spoken sentences, no markdown.
    - Puts a space between clauses.
    - The ASR caveat: English words may arrive in Thai script, numbers as words.
    - Never asks the user to spell emails.
    - Writes need confirmation.
    - Today's ISO date and the timezone.
  - **`metrics.py`:** `TurnTimer` per the interface.
  - **`main.py`:** `NanoAgent(instructions=build_instructions(date.today()))`, plus an entrypoint that:
    - Builds `AgentSession(stt=TyphoonSTT(ws_url=s.asr_ws_url, latency_ms=s.asr_latency_ms, commit_timeout=<S4 value>), llm=make_llm(s), tts=make_tts(s), turn_handling=TurnHandlingOptions(turn_detection="manual"))`.
    - Starts it on the room and calls `session.input.set_audio_enabled(False)`.
    - Registers the RPCs exactly as in LiveKit's manual-turn example (`/agents/logic/turns/`):
      - `start_turn`: `interrupt()`, `clear_user_turn()`, `set_audio_enabled(True)`.
      - `end_turn`: `set_audio_enabled(False)`, `timer.mark("release")`, `await session.commit_user_turn(transcript_timeout=<commit_timeout>, stt_flush_duration=0.2)`, `timer.mark("transcript")`.
      - `cancel_turn`: `set_audio_enabled(False)`, `clear_user_turn()`.
    - On `agent_state_changed → speaking`, marks `first_audio` and logs `{"turn": n, **timer.summary(), "llm_ttft_ms": …, "tts_ttfb_ms": …}` as one JSON line. The LLM and TTS values come from `metrics_collected` events.
    - Uses the worker CLI pattern from the LiveKit Python voice-AI quickstart for livekit-agents 1.9.

  Run `uv run pytest -v`. Expected: all pass.

- [ ] **Step 3: Add livekit-server to compose.**
  - Get the latest release tag: `gh release view --repo livekit/livekit --json tagName -q .tagName`.
  - Add service `livekit`:
    - `image: livekit/livekit-server:<that tag>`
    - `command: --dev --bind 0.0.0.0 --node-ip 127.0.0.1`
    - `ports: ["127.0.0.1:7880:7880", "127.0.0.1:7881:7881", "127.0.0.1:7882:7882/udp"]`
  - Run `docker compose -f infra/docker-compose.yml up -d livekit && curl -s localhost:7880`. Expected: `OK`.

- [ ] **Step 4: Start the agent.** `cd agent && uv run python -m nano.main dev`. Expected: the worker registers with `ws://localhost:7880` (log line "registered worker").

- [ ] **Step 5: Implement `spikes/s5_ptt.py`.**
  1. Mint a token with `livekit.api.AccessToken("devkey", "secret")` (identity `harness`, room `s5-<unix_ts>`) and connect.
  2. Wait for the agent participant to join.
  3. Publish an `rtc.AudioSource(24000, 1)` track, and subscribe to the agent audio track and the `lk.transcription` text stream.
  4. For each fixture p1–p5:
     - `perform_rpc(destination_identity=agent, method="start_turn", payload="")`, then stream the wav in 10 ms frames at real-time pace, then `end_turn` and record `t_release`.
     - `first_audio` is the first agent frame with RMS > 500 after `t_release`.
     - Wait until agent audio has been silent for 1.5 s.
     - Record the user and agent transcripts.
  5. **Barge-in check:** run p1 again; 0.5 s after the agent's first audio, call `start_turn` and measure the time until agent RMS stays < 500 for 100 ms. Then call `cancel_turn`.
  6. Print a table (phrase, user transcript, agent reply, release→first audio ms, barge-in stop ms). Also print medians alongside the agent's JSON timing lines (copy them from the agent console).

- [ ] **Step 6: Run.** With `asr`, `livekit` and the agent running: `uv run python -m spikes.s5_ptt`. Expected: 5 rows with non-empty replies and one barge-in measurement.

- [ ] **Step 7: Write `docs/spikes/S5-ptt.md`.**
  - The table and the per-stage breakdown (asr / llm_ttft / tts_ttfb).
  - **Verdict** against "end-to-end PTT works; median release→first audio ≤ 1.5 s; barge-in stops audio ≤ 300 ms".
  - If the transcript arrives late, tune `stt_flush_duration` / `commit_timeout` and record the final values.
  - Update the README row.

- [ ] **Step 8: Commit.** `git commit -m "feat(agent): minimal push-to-talk Nano agent; spike(S5) end-to-end latency"`

---

### Task 9: MCP elicitation client and Spike S1 (Google official MCP)

**Files:**
- Create: `agent/nano/mcp/__init__.py`, `agent/nano/mcp/eliciting.py`, `agent/tests/fakes/elicit_mcp_server.py`, `agent/tests/test_eliciting_server.py`, `agent/spikes/s1_google_mcp.py`, `docs/spikes/S1-google-mcp.md`, `docs/spikes/S1-google-tools.json` (generated)

**Interfaces:**
- Consumes: livekit `MCPServerHTTP` / `MCPToolset` (`livekit.agents.llm.mcp`), and mcp SDK 2 (`mcp.ClientSession(..., elicitation_callback=...)`, with callback signature `(context: ClientRequestContext, params: mcp.types.ElicitRequestParams) -> mcp.types.ElicitResult | mcp.types.ErrorData`).
- Produces (later used by the §7 gate):
  - `@dataclass(frozen=True) ElicitRequest(server_id: str, message: str, requested_schema: dict | None)`
  - `@dataclass(frozen=True) ElicitDecision(action: Literal["accept", "decline", "cancel"], content: dict | None = None)`
  - `ElicitationHandler = Callable[[ElicitRequest], Awaitable[ElicitDecision]]`
  - `ElicitingMCPServerHTTP(MCPServerHTTP)` with `__init__(self, url: str, *, server_id: str, on_elicit: ElicitationHandler, elicit_timeout: float = 60.0, **kwargs)`, where `kwargs` pass through to `MCPServerHTTP`.
  - It overrides `_run_client`, copying the livekit-agents 1.9.1 base body verbatim except that `ClientSession(...)` also receives `elicitation_callback=self._on_elicitation`.
  - The callback wraps the handler in `asyncio.wait_for(…, elicit_timeout)`. On timeout it returns `ElicitResult(action="cancel")`.

- [ ] **Step 1: Write the fake elicitation server.** Use `mcp.server.mcpserver.MCPServer("fake")` with:
  - `send_message(to: str, body: str) -> str`: calls `await ctx.elicit(f"Send email to {to}?", Confirm)`, where `Confirm` is a pydantic model with `confirm: bool`. It returns `"sent"` when the action is `accept` and `confirm` is true, otherwise `f"not sent: {result.action}"`.
  - `ping() -> str`: returns `"pong"` with no elicitation.

  Serve its streamable-HTTP ASGI app with uvicorn on a free `127.0.0.1` port in a pytest fixture yielding the URL (`…/mcp`).

- [ ] **Step 2: Write the failing tests.**

```python
async def call(server, name, args):
    ts = await MCPToolset(id="t", mcp_server=server).setup()
    tool = next(t for t in ts.tools if get_raw_function_info(t).name == name)
    try:
        return await tool(raw_arguments=args)
    finally:
        await ts.aclose()

async def test_accept_runs_tool(fake_url):
    seen = []
    async def handler(req): seen.append(req); return ElicitDecision("accept", {"confirm": True})
    out = await call(ElicitingMCPServerHTTP(fake_url, server_id="fake", on_elicit=handler), "send_message", {"to": "a@b.com", "body": "hi"})
    assert "sent" in str(out) and "not sent" not in str(out)
    assert seen[0].server_id == "fake" and seen[0].message == "Send email to a@b.com?"

async def test_decline_does_not_run(fake_url):
    async def handler(req): return ElicitDecision("decline")
    out = await call(ElicitingMCPServerHTTP(fake_url, server_id="fake", on_elicit=handler), "send_message", {"to": "a@b.com", "body": "hi"})
    assert "not sent: decline" in str(out)

async def test_handler_timeout_cancels(fake_url):
    async def handler(req): await asyncio.sleep(5); return ElicitDecision("accept", {"confirm": True})
    srv = ElicitingMCPServerHTTP(fake_url, server_id="fake", on_elicit=handler, elicit_timeout=0.2, client_session_timeout_seconds=5)
    assert "not sent: cancel" in str(await call(srv, "send_message", {"to": "a@b.com", "body": "hi"}))

async def test_tools_without_elicitation_unaffected(fake_url):
    async def handler(req): raise AssertionError("should not elicit")
    assert "pong" in str(await call(ElicitingMCPServerHTTP(fake_url, server_id="fake", on_elicit=handler), "ping", {}))
```

- [ ] **Step 3: Run the tests and confirm they fail.** Then implement `nano/mcp/eliciting.py`. Before copying, read the installed base `_run_client` (`uv run python -c "import inspect, livekit.agents.llm.mcp as m; print(inspect.getsource(m.MCPServer._run_client))"`). Map `params.message` / `params.requested_schema` (use the attribute names in the installed `mcp.types.ElicitRequestParams`) into `ElicitRequest`. Run again. Expected: 4 passed.

- [ ] **Step 4: Google setup (manual, done by the user).**
  1. In a new GCP project, follow "Configure MCP servers" (`https://developers.google.com/workspace/guides/configure-mcp-servers`) using **Quick setup for personal use**.
     - Ensure the Calendar, Gmail and People MCP servers are enabled.
     - Ensure the OAuth client has "Use this client for an AI-powered agent" ticked.
     - If the client type is Web, add the redirect `http://localhost:8765/`.
  2. Save the client JSON to `secrets/google_client_secret.json`.
  3. Copy the exact endpoint URLs and the scope list for Calendar, Gmail and People from the guide into `docs/spikes/S1-google-mcp.md`.

- [ ] **Step 5: Implement `spikes/s1_google_mcp.py`.**
  1. Run `google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(GOOGLE_CLIENT_SECRET_PATH, SCOPES).run_local_server(port=8765)` and cache credentials in `secrets/google_token.json`. The token is never printed.
  2. For each of calendar, gmail and people (URLs from Step 4), open `ElicitingMCPServerHTTP(url, server_id=…, on_elicit=log_and_accept, headers={"Authorization": f"Bearer {creds.token}"}, client_session_timeout_seconds=30)`.
     - List tools and append `{server, name, description, input_schema, annotations}` to `docs/spikes/S1-google-tools.json`.
  3. Run these calls, timing each:
     - calendar: list today's events
     - gmail: search threads with query `newer_than:1d`
     - people: search for a contact name the user provides via `--contact`
     - gmail: send to the user's own address, subject `nano S1 elicitation test <ts>`
  4. Then search Gmail for that subject to confirm delivery.
  5. `log_and_accept` prints the message and schema and returns `ElicitDecision("accept", <minimal valid content for the schema>)`.

- [ ] **Step 6: Run.** `uv run --group spikes python -m spikes.s1_google_mcp --contact "<a real contact name>"`. Expected: the browser consent completes, every step prints OK or an error, and the tools JSON is written.

- [ ] **Step 7: Write `docs/spikes/S1-google-mcp.md`.**
  - Does a personal @gmail.com account work (yes/no plus the exact error)?
  - Did the send elicit? Was it answered from code, and did the mail arrive?
  - Which tools carry a `readOnlyHint` and which elicit.
  - Latency for each call.
  - The real tool names, to replace the placeholders in design §6.1.
  - **Verdict.** If personal accounts are rejected or elicitation can't be answered, record "fallback: workspace-mcp" per design D11.
  - Update the README row.

- [ ] **Step 8: Commit.** `git add agent/nano/mcp agent/tests agent/spikes/s1_google_mcp.py docs/spikes && git commit -m "feat(agent): MCP client with elicitation callback; spike(S1) Google official MCP"`

---

### Task 10: Fold the spike results into the design

**Files:**
- Modify: `docs/design.md` (§3 decisions affected, §5.2–5.4 values, §6.1 tool names, §13 status), `docs/spikes/README.md`

- [ ] **Step 1: Update the README table.** Every S1–S5 row shows pass or fail, its headline numbers, and a link to its doc.

- [ ] **Step 2: Update `docs/design.md`.**
  - §6.1 tool names from `S1-google-tools.json`.
  - §5.3 the thinking `extra_body`, if any.
  - §5.4 the confirmed TTS format and sample rate.
  - §5.2 the chosen `latency_ms` and `commit_timeout`.
  - §5.5 the measured budget row values.
  - §13 a "Result" column.
  - Do not change any decision row in §3 on your own. Record a failed spike's fallback as **"Proposed"** for the user to approve.

- [ ] **Step 3: Verify.** `cd agent && uv run pytest -v`. Expected: all non-integration tests pass.

- [ ] **Step 4: Commit.** `git commit -m "docs: record spike results S1–S5 in design"`

# Nano (นาโน) — Voice Assistant Design

| | |
|---|---|
| Status | Draft v1.1 — decisions settled 2026-12-05; spikes S2–S5 run 2026-12-06/07 (results in §13.1); S1 (Google MCP) run 2026-12-07: partial pass |
| Scope | v1: Thai push-to-talk voice assistant with Google Calendar + Gmail over MCP, web frontend |
| Later | Hands-free VAD, Drive, more MCP servers |

## 1. Summary

Nano is a personal, single-user voice assistant that speaks Thai. It is a **cascaded pipeline** (STT → LLM → TTS) built on **LiveKit Agents (Python)**. It reaches external systems **only through MCP servers**, starting with Google Calendar and Gmail. v1 runs entirely on one Windows laptop, as a desktop app (D18) that starts every service itself. The UI is a Vite + React SPA inside it. Docker compose with a browser is the alternative.

## 2. Goals and non-goals

**Goals (v1)**
- Push-to-talk Thai conversation, with ≤ 1.5 s typical latency from PTT release to the first audio of the reply. **Measured so far: median 2.6 s** (§5.5; full v1 agent, Responses `low` over WebSocket, tools enabled), with the LLM and ASR now the largest parts.
- Calendar: list events, find free time, create/move/delete events. Gmail: search, read/summarize, draft, reply/send.
- No write action ever runs without explicit confirmation **enforced in code**.
- Adding a new integration is a config entry (an MCP server), not new agent code.
- Every session is inspectable afterwards: transcript, tool calls, confirm decisions, per-turn latency.

**Non-goals (v1)**
- Multi-user / multi-tenant, sign-up, remote access.
- Hands-free VAD turn-taking and wake word.
- Memory across sessions (beyond a static profile).
- Google Drive (v1.1), other MCP servers (later).
- Dictating raw email addresses.

## 3. Decisions

| # | Area | Decision |
|---|---|---|
| D1 | Audience | Personal, single user. A personal **@gmail.com** account. A `user_id` is still carried in data models. |
| D2 | Language | Thai with light English. The UI labels are English. |
| D3 | Agent runtime | Python, LiveKit Agents ≥ 1.9 (`uv`). |
| D4 | LiveKit server | **Self-hosted** `livekit-server` 1.13.11, a Windows program (`infra/livekit.yaml`). |
| D5 | Runtime location | Everything on this laptop, as **plain Windows programs** started by the desktop app (**revised 2026-12-29**, was docker compose, which still works; `docs/spikes/S9-desktop.md`). |
| D6 | STT | Self-hosted **`typhoon-ai/typhoon-asr-realtime`** as a separate GPU service (`services/asr`, our own small WS server) plus a thin custom LiveKit STT plugin. The whole utterance is transcribed on release. Replaced `typhoon-asr-streaming-115m` on 2026-12-27: it was much less accurate, and push-to-talk does not need its interim text. Since 2026-12-28 Settings can choose **Paxa PoopeyASR** instead; the same service loads both and Typhoon stays the default (S8). **Revised 2026-12-29:** the desktop app runs `services/asr-rs`, the same protocol in Rust on the CPU; the Python service remains for Docker. |
| D7 | LLM | **OpenAI `gpt-6-luna`**, called directly on the **Responses API** with `reasoning effort "low"` (**revised 2026-12-07** from DeepSeek V4.1 Flash via TokenMe, whose time to first token was 2.4 s; S3/S3b; Responses + `low` chosen by you after S3c). **Selectable since 2026-12-27:** Settings picks OpenAI or Claude Code, and the model (§5.3.1); `gpt-6-luna` stays the default. |
| D8 | TTS | **`paxa-tts-flash-v2`** called directly over its live WebSocket (**revised 2026-12-07**, was TokenMe `audio.speech`), voice **`kaprao`** (male) by default and chosen on the Settings page (**2026-12-28**), `pcm` 24 kHz. Text is chunked by a Thai-aware splitter. About 100 ms to first audio (S2b). The local Wayu voice is the alternative (§5.4). |
| D9 | Turn-taking | **Push-to-talk** (`turn_detection="manual"`). Pressing PTT barges in. VAD is deferred. |
| D10 | Integrations | **MCP for everything**, declared in `mcp_servers.yaml`. |
| D11 | Google | **`workspace-mcp`** (taylorwilsdon/google_workspace_mcp, pinned, local single-user server over streamable HTTP) for Gmail, Calendar and Contacts. **Revised 2026-12-07** (you chose it, Option B): Google's own Gmail MCP hides all received mail for a personal account (S1), while `workspace-mcp` shows it (S1b). |
| D12 | Write safety | One **pending-action gate** in code. Google's MCP elicitation feeds the same gate. Confirmation is by voice (LLM tool) or UI buttons, with a 60 s expiry. A question from a running PC task comes by itself, so a voice yes counts only if you began to speak after it was read out. |
| D13 | Recipients | Resolved by lookup only (People + recent Gmail correspondents). Never dictated. |
| D14 | Google OAuth | **Revised:** `workspace-mcp` owns the Google sign-in and the token refresh (credential file in `data/google/`). The **Connections** page shows status and opens the consent URL; `api/` no longer stores tokens. |
| D15 | Tool scaling | A flat agent (~10 tools) for now. Past ~12 tools, a router hands off to per-domain agents. |
| D16 | Memory | None across sessions in v1. A static profile only. |
| D17 | Frontend | Vite + React SPA, Tailwind + shadcn/ui + LiveKit Agents UI. |
| D18 | Desktop | A **Tauri 2** app (`desktop/`) on Windows is the main way to run Nano; the browser still works. It wraps `web/` and starts and watches all the services ([spec](superpowers/specs/2026-12-28-desktop-app-design.md)). |
| D19 | Repo | Monorepo: `agent/`, `api/`, `web/`, `services/`, `desktop/`, `infra/`. |
| D20 | Testing | pytest text-mode agent tests (MCP mocked) plus unit tests. Manual voice testing on top. |
| D21 | Session history | One JSON file per session on disk, served by the API. |
| D22 | PC control | `services/pc-control`, a small Windows program, opens apps, controls music and volume, types dictated text, and does multi-step work inside one app through a second Claude (`pc_task`). Any installed app, allowed by you on first use (§6.3). |

## 4. Architecture

```
 Nano window (or a browser)                          programs on the laptop
┌──────────────────────────┐        WebRTC       ┌───────────────────┐
│ web/  Vite+React SPA     │◄───────────────────►│ livekit-server    │
│  - PTT (hold / Ctrl+Space)│  audio + RPC +      │ (self-hosted SFU) │
│  - orb, transcript, cards │  text streams       └─────────┬─────────┘
│  - Connections/Settings/  │                               │ room
│    History                │                     ┌─────────▼──────────────────────────┐
└────────────┬─────────────┘                     │ agent/  LiveKit Agents worker (Py) │
             │ HTTP (token, history)            │  - AgentSession (manual turns)     │
┌────────────▼─────────────┐   access token      │  - AsrSTT plugin ──WS──┐       │
│ api/  FastAPI            │◄────────────────────│  - openai.LLM (gpt-6-luna) │       │
│  - LiveKit tokens        │   session JSON       │  - PaxaTTS (WS live)    + │       │
│  - settings (SQLite)     │   (shared volume)    │    Thai splitter          │       │
│                          │                     │  - MCP layer + confirm gate│       │
│  - history file listing  │                     └──────┬─────────────────────┼───────┘
└──────────────────────────┘                            │ MCP (streamable HTTP) │
                                                        ▼                       ▼
                         workspace-mcp (Gmail / Calendar / Contacts;    ┌──────────────┐
                         owns Google OAuth, :8001)                        │ services/asr │
                                                                         │ Typhoon ASR  │
                         OpenAI (LLM) · Paxa (TTS)                       │ Rust, CPU    │
                                                                         └──────────────┘
```

### 4.1 Components

| Component | Responsibility |
|---|---|
| `web/` | The UI (§10). Gets a LiveKit token from `api`, joins the room, publishes the mic track, and calls PTT RPCs. Renders transcriptions, state, and cards from agent text streams. Sends confirm decisions. |
| `api/` | FastAPI. `POST /token` (LiveKit JWT, localhost only), Google connection status and consent link (the sign-in itself belongs to `workspace-mcp`, §8), health aggregation, session-history listing and reading. SQLite for connections and settings. |
| `agent/` | LiveKit worker. Session setup, PTT RPC handlers, persona prompt, MCP integration layer, confirm gate, UI event emission, session-log writer, latency metrics. |
| `desktop/` | The Windows app: the window and popup, the global key, the tray, and a supervisor that starts every service below plus `agent/` and `api/`, restarts them, and ends them with Nano (one Windows job per service). A port that already answers is used as it is. The page joins a room once `/health` says the services are up. |
| `services/asr-rs/` | Speech recognition for the app: Typhoon and PoopeyASR in Rust on the CPU, behind a WebSocket. `services/asr/` is the same service in Python for Docker. |
| `services/wayu-tts/` | The local voice, on the GPU. Runs only while it is chosen in Settings. |
| `services/workspace-mcp/` | The pinned `workspace-mcp` package. |
| `services/pc-control/` | Runs on Windows even beside the containers. MCP server on `127.0.0.1:8091`; the only part that touches Windows apps. Enforces what may be touched and draws Nano's cursor (§6.3). Optional. |
| `livekit-server` | The official Windows build, keys from `.env`. Signalling on 127.0.0.1; sound on 7882/udp on this PC's IPv4 addresses, because a WebRTC socket on a network address cannot reach 127.0.0.1 on Windows. The app restarts it when those addresses change. |

## 5. Voice pipeline

### 5.1 Turn flow (push-to-talk)

```
user holds PTT ──► RPC start_turn
                     session.interrupt()           # barge-in: stop Nano speaking
                     session.clear_user_turn()
                     stt stream reset (new utterance)
                     session.input.set_audio_enabled(True)
   (audio frames → AsrSTT → ASR service)
user releases  ──► RPC end_turn
                     session.input.set_audio_enabled(False)
                     await session.commit_user_turn(transcript_timeout=…, stt_flush_duration=small)
                     → final transcript → LLM → (tools?) → Thai splitter → TTS → audio
user presses Esc ► RPC cancel_turn → set_audio_enabled(False); clear_user_turn()
```

- Empty transcripts are dropped by `on_user_turn_completed`, which raises `StopResponse`.
- **Release tail (S5):** WebRTC still delivers the last ~50–200 ms of audio after the release RPC. `end_turn` should wait ~0.2 s before disabling input and committing, so the last word isn't cut off.
- The STT plugin **must declare `manual_flush=True`**. Otherwise `commit_user_turn` pushes silence instead of flushing and every commit times out (S5).
- **Filler before tool calls (decided 2026-12-07, S3c):** the persona tells the model to say one short Thai phrase (such as `ขอเช็คให้สักครู่ครับ`, saying only that it is checking) before any tool call. LiveKit speaks that text, runs the tool while it plays, then asks the model again with the result and speaks the answer (up to `max_tool_steps`). Measured: 27/27 with the instruction against 0/27 without; the first spoken word comes at ~0.5 s instead of ≥ 1.6 s + tool time; tool choice is not worse (50 vs 45 exact matches of 54); cost +22 % (about $0.03 per 1,000 tool turns). A code-side fixed filler for tool calls slower than ~1 s stays as a fallback if the model skips it.

### 5.2 STT — Typhoon ASR Realtime

- **Model:** `typhoon-ai/typhoon-asr-realtime`. FastConformer-Transducer, 114M, Thai, CC-BY-4.0, model card CER ≈ 9.8%. Despite the name it is used as a whole-utterance model: push-to-talk hands it everything at once on release.
- **Why not the streaming 115M:** on the same six TTS phrases (2026-12-27) mean CER was 1.2% against 7.6%, 6.9% against 10.9% with a quiet mic, and 6.9% against 9.2% with room noise. It also writes English words in Latin script more often.
- **Cost (RTX 4050 Laptop):** about 1 GB of VRAM; 51 ms for 2 s of audio, 74 ms for 20 s. CPU with 4 threads also works (0.15–0.8 s).
- **Service (`services/asr/serve.py`):** a subset of the OpenAI Realtime transcription events: `input_audio_buffer.append` (base64 PCM16, 16 kHz) / `commit` → `…transcription.completed`. No interim deltas. Several connections may be open; one utterance is transcribed at a time. One model is in memory; the one used last loads before the port opens. `services/asr-rs` speaks the same protocol: same text on 41 of 42 clips (the other differs in spaces), median 34 ms against 214 ms for Typhoon in the container.
- **Plugin (`agent/nano/stt/asr.py`):** a `stt.STT` with `streaming=True, interim_results=False`. It opens **one WS per utterance** and closes it after the final. Audio goes up in 200 ms groups while the button is held. A LiveKit flush (from `commit_user_turn`) sends `commit`, and `.completed` maps to `FINAL_TRANSCRIPT` + `END_OF_SPEECH`. The commit timeout is 2.5 s. The agent sends a silent warm-up utterance, naming the chosen model, at session start and after the choice changes.
- **Known limits:**
  - No live text while the user is speaking.
  - Numbers come out as Thai words, and English words are sometimes misspelled or written in Thai. The LLM prompt says so explicitly.
  - Recipients and app names are resolved by lookup, never by spelling (D13).
  - Losing the first 200 ms of speech drops the first word. The agent only takes audio once `start_turn` arrives, so speaking the instant the button goes down may clip it (not yet measured).

**PoopeyASR (2026-12-28).** `paxalabs/paxa-poopeyasr-50m` (50M, CC BY-SA 4.0, self-hosted: it is not on
the Paxa API) is the second choice. `session.update` names the model and its boost words in
`session.audio.input.transcription`. The weights are gated and downloaded once into the
`asr-models` volume; without them the service serves Typhoon alone. On the phrase fixtures it was
more accurate and faster than Typhoon (`docs/spikes/S8-poopeyasr.md`); not yet judged on a real
voice.

**Applying settings (2026-12-28).** The Settings page saves a draft in one request, then calls the
agent RPC `apply_settings`. The agent re-reads the settings and switches ASR, LLM, voice, particle
and name without clearing the conversation. While it is replying it answers `later` and switches
when the reply is over, because switching would cut the reply off.

### 5.3 LLM — OpenAI `gpt-6-luna`

- `livekit.plugins.openai.responses.LLM(model="gpt-6-luna", reasoning=Reasoning(effort="low"), max_output_tokens=500, store=False, use_websocket=True)` (`agent/nano/providers/openai_llm.py`). **Decision (you, 2026-12-07): Responses API with `low` effort.**
- **Why the Responses API:** on `/v1/chat/completions` this model accepts function tools only with `reasoning_effort="none"` (other values return 400, and `minimal` isn't accepted); `low` with tools works only on `/v1/responses`.
- **`store=False`:** OpenAI doesn't keep the conversation (calendar and mail content); the plugin sends the full context each turn instead of a `previous_response_id`. **`max_output_tokens=500`** bounds a reply and its reasoning.
- **Transport:** the plugin's Responses client defaults to a persistent WebSocket (prewarmed at session start). A quick check through the plugin showed WebSocket and plain HTTPS about equal (median first output 700 ms against 673 ms, 4 warm turns each, `low`, persona prompt, one tool); `make_llm(..., use_websocket=False)` switches to HTTPS.
- Measured (S3b): 9/10 correct first tool calls, median time to first token **643 ms** (p90 848 ms), no errors in 30 requests. The one miss looked up a contact before replying to an email, which is reasonable.
- Alternatives measured: Gemma 4 26B A4B on OpenRouter (paid route 10/10, 838 ms; the free routes are rate-limited or return 503 about half the time) and DeepSeek V4.1 Flash via TokenMe (9/10, 2366 ms).
- Streaming responses with tool calling. `max_tool_steps` stays at the default of 3. The prompt is kept small for time to first token.
- **Reasoning effort (S3c):** measured `none`, `low` and `medium`; you chose `low`. `low` uses 12–16 reasoning tokens per call, scored the same as `none` on tool choice when the acceptable first steps are scored fairly (60/60 each), and costs about 6–11 % more with similar latency (median first output 582 ms against 647 ms in the rescored run). `none` would have kept the chat endpoint; it was not chosen. `medium` (63–75 reasoning tokens) doubles the time to first output without the filler (1.05 s against 0.57 s), costs 34–40 % more and gives the same tool choice. Cost at the third-party list price ($0.10/M input, $0.50/M output) is about $0.15–$0.20 per 1,000 tool turns.
- **Times and numbers:** the model sometimes writes times as digits ("10:00–11:00 น."); the persona must say to phrase them in words.

**Persona prompt (outline)**
- You are Nano (นาโน), a male Thai assistant. You always end polite sentences with ครับ. You answer in short spoken Thai: 1–3 sentences, no markdown, no lists, and times and numbers phrased naturally.
- You put a space between clauses. The TTS splitter depends on this.
- User transcripts come from Thai ASR, so English words may be in Thai script and numbers spelled out. Interpret them generously.
- You never ask the user to spell email addresses. Look up people by name.
- Writes need confirmation. Read back a short summary and wait.
- Before any tool call, say one short phrase that you are checking (nothing more), then call the tool.
- Static profile: user name, timezone `Asia/Bangkok`, primary calendar, and today's date, injected per session.

#### 5.3.1 Claude Code as the LLM (2026-12-27)

- `ClaudeCodeLLM` (`agent/nano/providers/claude_code.py`) drives the official Claude Code CLI through `claude-agent-sdk`, signed in with the user's own Claude plan (`CLAUDE_CODE_OAUTH_TOKEN`, from `claude setup-token`). `ANTHROPIC_API_KEY` is blanked for it so a key is never billed by accident.
- **LiveKit still runs the tools.** A tool call from Claude is emitted as a normal function call while its MCP request stays open; the next `chat()` brings the output back. The gate, cards, fillers and session log are unchanged.
- **Interruptions:** the CLI turn is interrupted; what the user heard and any finished tool output go in front of their next words. If the process dies, a new one gets the whole conversation.
- **Files and the web (2026-12-31):** the CLI's own `Read`, `Glob`, `Grep`, `WebSearch` and `WebFetch` are on. The CLI runs them itself, so they show no card and are not in the session log (`agent.log` names them). Passwords, keys, `.env` and browser logins are refused to the file tools (`SECRET_FILES`). What it reads goes to Anthropic. OpenAI models do not have these.
- **It speaks before it looks (2027-01-01).** These tools run inside one reply, and the voice holds back a reply's last words until more text comes, so "let me search" was heard only with the result (12 s of silence). `ClaudeCodeLLM` now marks a pause when such a tool begins, and `NanoAgent.llm_node` turns it into LiveKit's `FlushSentinel`: what came before is spoken at once. If the model said nothing first, Nano says a short fixed line.
- **What it reads may carry instructions.** After a look, typing or an app task in the same turn asks first, as after mail. After private content (mail, a file, a command's output), `WebFetch` is refused until the user speaks again: an address could carry that content out (`_look_guard`).
- **Commands and file changes** are Nano's own tools, not the CLI's, so that they go through the gate (§6.4).
- **Locked down:** no other built-in tools, user settings, CLAUDE.md, browser or saved sessions. It refuses to run if the CLI lists any other tool (a host config was seen adding browser control).
- **Switching:** `SwitchableLLM` is rebuilt from the settings on connect, on Save (when the LLM or the instructions changed) and on New session. Error codes `llm_auth` and `llm_limit` tell the user to fix the sign-in or switch provider.
- Measured through these classes (5 warm turns per model, median): time to first output Luna 0.62 s, GPT-6.2 Sol 0.86 s, GPT-6.1 Terra 1.11 s, Haiku 5.5 0.94 s, Sonnet 5.6 0.89 s, Opus 5.6 1.27 s; answer after tools 1.23, 2.25, 3.11, 2.45, 3.17, 4.64 s. The live behaviour tests pass 9/9 on Luna and the three Claude models.

- **The same lockdown runs the worker of `pc_task`** (§6.3): `locked_options` is shared, with the worker's six tools instead of Nano's, and no file or web tools.

#### 5.3.2 Reasoning effort per model (S6, 2026-12-27)

Settings keeps one effort per model (default `low`); Save applies it. OpenAI's output cap grows with effort, because reasoning counts as output and 500 tokens would run out before any speech.

Seconds until a clause is ready for the TTS (`agent/spikes/s6_effort.py`; medians of 4-5 chat turns and 5-6 tool turns; canned instant tool results). Hearing it takes about 0.4 s more (release tail, ASR, TTS), and a real Google call adds its own time before the answer. Columns are separate medians, so they need not add up.

| Model | Effort | Chat: first speech | Tool turn: first speech | Tool turn: answer | Gap | Slowest answer |
|---|---|---|---|---|---|---|
| gpt-6-luna | none | 0.5 | 0.6 | 1.1 | 0.4 | 2.2 |
| gpt-6-luna | low | 0.4 | 0.6 | 0.9 | 0.3 | 1.1 |
| gpt-6-luna | medium | 0.6 | 0.9 | 1.6 | 0.7 | 3.3 |
| gpt-6-luna | high | 0.6 | 1.1 | 2.0 | 0.8 | 3.6 |
| gpt-6-luna | xhigh | 0.6 | 1.2 | 2.0 | 0.8 | 4.4 |
| gpt-6-luna | max | 0.7 | 1.7 | 2.7 | 1.0 | 6.9 |
| gpt-6.2-sol | low | 0.6 | 1.2 | 1.9 | 0.6 | 2.3 |
| gpt-6.2-sol | medium | 0.7 | 1.3 | 2.2 | 0.9 | 4.6 |
| gpt-6.2-sol | high | 0.8 | 1.4 | 2.8 | 1.3 | 7.8 |
| gpt-6.2-sol | xhigh | 0.8 | 1.7 | 6.3 | 4.2 | 9.1 |
| gpt-6.2-sol | max | 1.5 | 3.5 | 14.4 | 10.8 | 29.5 |
| gpt-6.1-terra | none | 0.9 | 1.5 | 2.5 | 0.9 | 3.9 |
| gpt-6.1-terra | low | 0.9 | 1.6 | 2.8 | 1.2 | 3.6 |
| gpt-6.1-terra | medium | 1.3 | 1.7 | 3.5 | 2.0 | 4.8 |
| gpt-6.1-terra | high | 1.0 | 2.0 | 5.5 | 3.4 | 10.1 |
| gpt-6.1-terra | xhigh | 0.9 | 2.3 | 6.5 | 4.2 | 17.0 |
| gpt-6.1-terra | max | 1.8 | 3.9 | 17.0 | 13.1 | 36.2 |
| claude-haiku-5-5 | low | 0.9 | 1.6 | 2.6 | 1.2 | 3.6 |
| claude-haiku-5-5 | medium | 0.9 | 1.5 | 3.0 | 1.4 | 3.6 |
| claude-haiku-5-5 | high | 0.9 | 1.5 | 3.0 | 1.6 | 4.0 |
| claude-haiku-5-5 | xhigh | 1.0 | 1.9 | 6.5 | 4.5 | 8.1 |
| claude-haiku-5-5 | max | 1.7 | 4.3 | 16.6 | 12.5 | 23.5 |
| claude-sonnet-5-6 | low | 1.1 | 1.6 | 3.3 | 1.8 | 4.5 |
| claude-sonnet-5-6 | medium | 1.1 | 1.6 | 3.7 | 2.1 | 4.9 |
| claude-sonnet-5-6 | high | 1.2 | 2.0 | 4.1 | 2.5 | 6.0 |
| claude-sonnet-5-6 | xhigh | 1.2 | 2.1 | 5.4 | 3.6 | 6.9 |
| claude-sonnet-5-6 | max | 2.2 | 3.8 | 12.0 | 9.5 | 22.8 |
| claude-opus-5-6 | low | 1.1 | 1.8 | 3.6 | 1.7 | 4.0 |
| claude-opus-5-6 | medium | 1.1 | 1.8 | 3.7 | 1.9 | 4.2 |
| claude-opus-5-6 | high | 1.2 | 2.0 | 4.4 | 1.6 | 4.9 |
| claude-opus-5-6 | xhigh | 1.3 | 2.2 | 5.0 | 1.9 | 6.4 |
| claude-opus-5-6 | max | 1.4 | 4.1 | 11.3 | 5.2 | 13.9 |

### 5.4 TTS — Paxa TTS Flash v2, direct WebSocket

(Revised 2026-12-07: the TokenMe route took 2.3 s to first audio, S2; the direct API takes ~100 ms, S2b.)

- `PaxaTTS` (`agent/nano/tts/paxa_direct.py`) is a streaming `livekit.agents.tts.TTS` over `wss://api.paxalabs.com/v1/tts/live`. `start` frame: `model="paxa-tts-flash-v2"`, `voice` from the `paxa_voice` setting (default `kaprao`), `format="pcm"`, `sample_rate=24000`. Auth is `Authorization: Bearer $PAXA_API_KEY`.
- **One socket per reply, opened as soon as the stream is created,** so the connection setup overlaps the LLM's time to first token. LLM text goes through the Thai splitter, and each clause is sent as `text` + `flush` (one synthesis leg per clause); the audio frames are pushed as they arrive. After the last clause the plugin sends `end` and waits for `done`.
- **Barge-in:** an interrupted reply sends `cancel` and closes the socket. This matters because an open socket holds one of the account's concurrent slots (the free plan has one), so the next reply could not connect while the old socket is still open.
- **Errors:** an `error` event carries `code` (for example `{"type":"error","code":"rate_limited","retry_after":15}`) and maps to `APIStatusError` (429 for `rate_limited` and `concurrency_limited`). LiveKit retries only when no audio was sent yet.
- **Thai-aware splitter (`agent/nano/tts/thai_tokenizer.py`):**
  - Split on `. ! ? ฯ …` and newlines, **plus whitespace between Thai clauses**.
  - Enforce a min chunk of ~12 chars, so tiny fragments aren't sent alone.
  - Enforce a max chunk of ~80 chars, falling back to a PyThaiNLP word boundary.
- Paxa `language` stays at `auto`, so English words in Thai keep their English reading.
- **Free-tier limits (account in use):** 10 requests/min, 1 concurrent, 100 credits. Every clause is one request, so a 2–3 clause reply uses 2–3 of the 10. In S5, the 5th–6th replies in a minute hit `rate_limited`, and one reply stopped mid-sentence. A paid plan lifts both limits; v1 should also speak a short apology on a 429 and avoid splitting short replies into many clauses.
- **Local alternative (2026-12-27):** Settings → Voice can swap Paxa for `wayu` (`services/wayu-tts`, Wayu-Paxa-TTS-Edge, voice `f_young_warm`, CC-BY-NC weights). It does not stream, so `WayuTTS` sits behind `tts.StreamAdapter` with the same Thai splitter. `SwitchableTTS` applies the choice on Save or **New session**. The app runs it only while it is chosen (about 2 GB of RAM and 0.7 GB of VRAM; ready in 15–30 s); in Docker it is behind the compose profile `wayu`. On the RTX 4050 a sentence takes about 0.2 s.
- **Pending:** how `kaprao` pronounces mixed Thai/English (`p6.wav`) hasn't been listened to yet.
- **Fallback:** the earlier TokenMe path (`nano/providers/tokenme.py`, `wav` via `audio.speech` behind a `StreamAdapter`) still exists and is tested, but isn't wired in.

### 5.5 Latency budget (PTT release → first audio, target typical ≤ 1.5 s)

| Stage | Budget | Measured (S5 v1 agent, `gpt-6-luna` Responses `low`, warm) |
|---|---|---|
| ASR finalize after release (flush) | 0.3 – 0.5 s | 0.09 – 1.0 s |
| LLM time to first token | 0.4 – 0.6 s | 0.5 – 1.4 s (0.8 – 2.3 s in the ASR-recovery turn) |
| First Thai clause → first TTS audio | 0.3 – 0.4 s | 0.13 – 0.17 s (agent-side `tts_first_ms`) |
| Transport / playout | ~0.1 s | within the rest |
| **Total** | **≤ 1.5 s** | **median 2.6 s (1.6 – 3.9 s)** with `gpt-6-luna` (Responses `low`) and direct Paxa |

The LLM time to first token (0.5–1.4 s inside the agent) and the ASR finalize (up to ~1 s) are the largest parts. The target is close but not met.

**Desktop app (2026-12-29):** median 1.75 s over 20 mixed turns, against 2.45 s over 40 other turns in Docker; the turns differ, so read it as "not slower".

*Measured 2026-12-07 with the full v1 agent: Responses API, `low`, WebSocket, 6 phrases (the first-audio time on tool turns is the filler phrase). Previously 2.5 s with chat completions and effort `none`.*

The agent records each stage per turn using LiveKit metrics plus its own timestamps. The values go to the UI dev overlay and the session JSON.

## 6. MCP integration layer

### 6.1 Config — `agent/config/mcp_servers.yaml`

```yaml
servers:
  google:                                   # workspace-mcp (S1b): one server for Gmail, Calendar and Contacts
    url: http://127.0.0.1:8001/mcp          # single-user, localhost only; holds the Google credentials
    auth: none
    allowed_tools:                          # 10 tools (D15 flat limit ~12)
      calendar: [get_events, query_freebusy, manage_event]
      mail:     [search_gmail_messages, get_gmail_message_content, get_gmail_messages_content_batch, get_gmail_thread_content, draft_gmail_message, send_gmail_message]
      contacts: [search_contacts]
    write_tools: [manage_event, draft_gmail_message, send_gmail_message]   # manage_event is gated by its `action`
    result_max_chars: {mail: 2000, calendar: 1500, contacts: 600}
    ui_cards: {get_events: events, search_gmail_messages: emails}
```

How `workspace-mcp` is run: `uvx --from workspace-mcp==2.8.0 workspace-mcp --single-user --transport streamable-http --permissions gmail:readonly+drafts+send calendar:full contacts:readonly`, with `GOOGLE_CLIENT_SECRET_PATH`, `GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8001/oauth2callback`, `WORKSPACE_MCP_PORT=8001` (the ASR container owns 8000), `USER_GOOGLE_EMAIL` (makes `user_google_email` optional on every tool), `WORKSPACE_MCP_HOST=127.0.0.1`. Tool names, arguments and timings come from S1b ([tools JSON](spikes/S1b-workspace-mcp-tools.json)); the S3 mock tool names are replaced by these.

Notes from S1b that the loader and gate must handle:
- **`manage_event` is action-multiplexed** (`create`, `update`, `delete`, `move`, `rsvp`), has about 35 parameters and `send_updates` defaulting to "all". Expose a trimmed schema to the model (title, start, end, attendees, location, description, action) and word the confirmation from `action` and the attendees who will be notified.
- **Mail search returns IDs** unless `include_headers=true` (one call, 1.26 s for 10 messages); bodies are long (about 7,000 characters for a promotional mail), so `result_max_chars` is applied hard. Treat mail text as untrusted data.
- **Times** go as RFC 3339 / local ISO with `timezone`; the prompt carries today's date and the time zone.
- **Contacts:** a contact may have a phone but no email (the test contact); the agent asks for an address. No fuzzy match (a one-letter misspelling finds nothing), so the lookup tries spelling variants.

### 6.2 Loader (`agent/nano/mcp/`)

- Builds one `mcp.MCPServerHTTP(url, transport_type="streamable_http", headers=…, allowed_tools=…)` per entry, wraps each in `mcp.MCPToolset`, and passes them in `tools=` on the `Agent`. A failing server is logged and marked unhealthy, and the agent continues without it.
- `tool_result_resolver` trims results to `result_max_chars` and strips noisy fields. If `ui_cards` maps the tool, it also emits a structured card to the UI.
- After `setup()`, tools in `write_tools` are **re-wrapped** by the confirm gate (§7).
- **Auth:** none on the agent side. `workspace-mcp` refreshes Google tokens itself; the agent only checks that the server is reachable (health) and reports "Google isn't connected" when a tool returns an authorization-required message.
- **Scaling (D15):** the total allowed tools are counted at startup. Above ~12, a router agent and per-`domain` agents with LiveKit handoffs take over. v1 stays flat.
- **Elicitation:** subclass `MCPServerHTTP` so the underlying `mcp.ClientSession` gets an `elicitation_callback` that converts the request into a gate pending action (§7). **Undocumented. S1 received no elicitation requests from Google's servers (`send_message` sends immediately), so the confirm gate wraps write tools itself.**

### 6.3 PC control (`services/pc-control`, `agent/nano/pc/`)

Full design: [2026-12-27-computer-use-design.md](superpowers/specs/2026-12-27-computer-use-design.md). Both phases are built. Results on real apps: [S7](spikes/S7-pc-control.md).

- **`pc_quick`:** one action known from what was said: `open_app`, `media` (play, pause, next, previous), `volume`, `type_text`, `stop_task`. Offered only when `NANO_PC_TOKEN` is set.
- **`pc_task`:** a goal inside one app. It returns at once; a worker (Claude Sonnet 5.6, `low`, a separate Claude Code process) looks, acts and looks again, and Nano speaks the result when nobody is talking. Offered only with a Claude sign-in. At most 25 actions and 3 minutes, one task at a time. "หยุด", Stop, Esc twice, New session and closing the page all stop it.
- **The worker sees** a numbered list of the window's controls and a picture of it. It presses by number, or by a place in the picture when the list lacks something. Every press names the view it was chosen from; one from an old view is refused.
- **Any installed app works without setup.** Nano asks on first use and remembers it in `data/pc-apps.json`. `apps.yaml` only adds Thai spellings and hints.
- **Questions during a task** are MCP elicitations from the Windows program, answered through the gate (§7). Names that sound risky (delete, buy, …) ask each time; the first press by picture asks once per task.
- **Low-risk commands run at once.** Typing asks first, through the gate (§7), if Nano has read mail in the same turn, because mail can carry hidden instructions.
- **The Windows program enforces the rules,** not the model: terminals, password managers, password fields and administrator windows are refused; sending is refused where there is a message box; Enter is pressed only for a search; typing stops if another window comes forward. Esc twice stops it in any app.
- **Access:** this machine only, a token of at least 32 characters, and no requests from web pages (Origin and Host checks).
- **A lost connection is never retried.** Nano says it is not sure the action happened.
- **Cursor:** a separate teal arrow with a small label. It never takes focus or moves your mouse, and screen captures leave it out.

### 6.4 Commands and file changes (`agent/nano/pc/shell.py`, 2026-12-31)

- **`run_command`** runs PowerShell 5.1 as the user, in their home folder. **`change_file`** creates, overwrites or edits one UTF-8 file. Offered on Windows with either LLM.
- **Every one asks first** (§7). The card shows the real command or text; the model's Thai description is only the headline. There is no undo.
- **A long command goes on in the background:** Nano waits 15 s for every command. One still running then gets the task card of `pc_task` (which also keeps the idle timer from starting a new session), and Nano tells the result when nobody is talking. At most 30 minutes, one command at a time; a second one asks before it replaces the first. "หยุด", Stop, New session and closing Nano end it. Esc twice does not. `stop_command`, `stop_task` and the Stop button all end both a command and an app task.
- A command does not see environment variables whose names look like secrets, but it can read any file the user can, `.env` included. The approval is the protection.
- What a command printed is trimmed to 4,000 characters and treated as untrusted. The command itself is in the session log.

## 7. Confirmation gate

The gate is the single mechanism for every side effect. It has two entry points:

1. **Wrapped write tool** (servers that don't elicit). The LLM calls `send_message(...)`. The wrapper **does not call MCP**. Instead it creates a `PendingAction` and returns a readback, such as `"รอการยืนยัน: ส่งอีเมลถึง <name> <addr> เรื่อง <subject>"`.
2. **Elicitation** (an MCP server that asks for approval during the call; used by `pc_task`, **unused by both Google layers** since neither `workspace-mcp` nor the official servers elicit). The callback creates a `PendingAction` that carries the elicitation future.

```
PendingAction { id, server, tool, args, summary_th, details(ui), created_at, expires_at(+60s), source: wrapper|elicitation }

           create                 confirm_pending_action / UI Approve
  (none) ─────────► PENDING ───────────────────────────────────────► EXECUTING ──► DONE | FAILED
                      │  cancel_pending_action / UI Cancel / 60 s timeout / new unrelated turn
                      └───────────────────────────────────────────► CANCELLED
```

- **One pending action at a time.** A new one replaces the old, which is cancelled.
- **Tools exposed to the LLM:** `confirm_pending_action(id)` and `cancel_pending_action(id)`. The LLM calls them when the user's next utterance clearly affirms or declines. Ambiguous replies lead to a re-ask.
- **UI:** a confirm card with full details, including the exact email address, body preview, and event time. Approve and Cancel buttons send `{action_id, decision}` over a text stream (or RPC) to the agent. This path is the same as the tool path.
- **Execution:** for a wrapper action, call the real MCP tool. For an elicitation, resolve the future with `accept`. Execution runs under `run_ctx.disallow_interruptions()`. The result is spoken briefly and the card is updated.
- **Invariant (tested):** no `write_tools` MCP call and no elicitation `accept` happens without a `PENDING → EXECUTING` transition caused by a confirm event.

## 8. Google OAuth (revised after S1/S1b)

- **Owner:** `workspace-mcp` runs the sign-in and the token refresh (single-user mode). `api/` no longer stores Google tokens, and the earlier `/connections/google/*` flow and `/internal/google/access-token` are dropped.
- **GCP project:** you create your own **Desktop app** OAuth client (done for S1; the JSON is in `secrets/google_client_secret.json`, gitignored) and point `GOOGLE_CLIENT_SECRET_PATH` at it. Set the consent screen **In production** (unverified, one-time warning) so refresh tokens don't expire after 7 days in "Testing". Enable the Gmail, Calendar and People APIs in the project.
- **Flow:** the first tool call without credentials returns an "authorization required" message with a Google consent URL; the Connections page shows that link, you approve in the browser, and the callback `http://localhost:8001/oauth2callback` stores the credentials.
- **Scopes (v1), narrowed with `--permissions gmail:readonly+drafts+send calendar:full contacts:readonly`:** Calendar read/write, Gmail read + compose + send, Contacts read-only. (Without the flag the server asks for 14 scopes, including `gmail.modify` and full Contacts.)
- **Storage:** a JSON file under `data/google/credentials/` (in Docker: the `google-creds` volume) holding the access and refresh tokens. S1b did not check whether it is encrypted; treat it like a password file and keep the folder out of backups and the repo.
- **Exposure:** in single-user mode the server needs no authentication, so anything that can reach `127.0.0.1:8001` can read your mail and calendar. Bind to localhost only and never publish the port.
- **Health:** an authorization-required or invalid-grant response turns the Google pill red, and the agent says it can't reach Google.

## 9. Agent ↔ UI protocol

| Direction | Mechanism | Payload |
|---|---|---|
| UI → agent | RPC `start_turn` / `end_turn` / `cancel_turn` | — |
| UI → agent | RPC `confirm_decision` | `{action_id, decision: "approve"\|"cancel"}` |
| UI → agent | RPC `new_session` | resets chat context and starts a new session log |
| agent → UI | LiveKit transcriptions | user final text, agent text synced to speech |
| agent → UI | agent state attribute | `listening / thinking / speaking / idle` (drives the orb) |
| agent → UI | text stream topic `nano.events` | JSON: `tool_call {name,status}`, `card {card: events\|emails, items}` (the key is `card`, not `type`, since `type` is the envelope), `confirm {action}` / `confirm_update {id,state}`, `latency {asr_ms, llm_ttft_ms, tts_first_ms, total_ms}`, `health {component, ok, detail}`, `error {code, message}` |

All event payloads are versioned with `{"v":1,"type":…}`.

## 10. UI

**Stack:** Vite, React, TypeScript, Tailwind, shadcn/ui, LiveKit Agents UI (shadcn registry), `@livekit/components-react`.

**Theme:** dark only. The base is near-black `#02060d` with one accent, teal `#45d6cf`. State is shown by how the orb moves, not by its colour; amber `#ffb454` appears for "waiting for your approval" and for a system meter above 85%. The font is Chakra Petch (Latin and Thai), falling back to IBM Plex Sans Thai. The UI language is English.

**Main screen** (2026-12-27 redesign, chosen by the user from mockups)
```
┌─ N·A·N·O                                        [New session] ⚡ 🕘 ⚙ ┐
│ ┌ Conversation ──┐                               ┌ Send this email? ─┐ │
│ │ You            │                               │ (only when asked) │ │
│ │ พรุ่งนี้มีประชุมไหม │            ◌ ◌ ● ◌ ◌            └───────────────────┘ │
│ │ ✓ Checked your │          (network orb)        ┌ System ─────────⌄┐ │
│ │   calendar     │                               ┌ Next up ────────⌄┐ │
│ │ Nano           │            Speaking           ┌ Connections ────⌄┐ │
│ │ มี 2 นัดครับ ...   │   [ Hold to talk ···· Ctrl+Space ]                   │
│ └────────────────┘                                                     │
└────────────────────────── floor grid ──────────────────────────────────┘
```

- **PTT:** hold the button or hold **Ctrl+Space** (window focused, not in a text field). Releasing either key ends the turn, and **Esc** while holding cancels. Pressing while Nano speaks barges in. The button fills and shows the mic level while held. The key is configurable in Settings. In the desktop app the same key works in any app, with a small popup.
- **Orb** (`web/src/orb/`): 2,100 linked nodes in plain WebGL. Listening shrinks it and pulls waves in with the mic level, thinking spins and twists it, speaking pushes waves out with Nano's voice, waiting for approval turns the core amber. Without hardware WebGL it is a still glow.
- **Conversation:** the user's final text, agent text, tool steps in plain words, event and email lists, past approvals, and an optional latency row. Only the messages scroll; **Latest** appears when scrolled up.
- **Approval:** the action waiting for a decision sits at the top of the right column. Once decided or expired it moves into the conversation.
- **Side panels** fold to a one-line summary and remember it (`localStorage`).
  - *System:* CPU, RAM, GPU, VRAM and uptime from `GET /system`, polled every 2.5 s. CPU and RAM are the whole Windows machine's, from `services/host-stats` (a small process on Windows, port 8090); without it the panel leaves them out. Speed is the last turn's release-to-first-audio time.
  - *Next up:* the next 3 events within 7 days from `GET /calendar/upcoming`, polled every minute and after Nano edits the calendar.
  - *Connections:* LiveKit, Agent, Speech recognition, Google, and PC control once the agent has reported it. Healthy is a slowly breathing green dot with no words. Loading, no signal and offline say so, and the last two link to Connections.
- **Session:** auto-connects on open, disconnects after 10 min idle or when the tab closes. **New session** resets the context. Transient errors show as toasts. A failed turn also gets a short spoken Thai apology.
- **Narrow windows (≤ 980 px):** one column: orb, side panels, conversation.

**Other screens**
- **Connections:** Google connect/disconnect and account email, plus each MCP server's status, tool count, and last error.
- **Settings:** mic and speaker selection, PTT key, dev latency overlay toggle, voice engine and voice with a sample button (`docs/superpowers/specs/2026-12-28-voice-picker-design.md`), and a persona view (name, voice, particle).
- **Session history:** a list of past sessions (date, duration, turns, tools used). Opening one gives a read-only replay of the transcript with tool calls and results, confirm decisions, and per-turn timings.

**Shell-agnostic rules:** the backend is reached only through `VITE_API_BASE_URL` and the LiveKit SDK. Nothing important lives in browser storage; `localStorage` is used only for UI preferences.

## 11. Data

- **SQLite (`api/`):** `settings` (Google tokens live in `workspace-mcp`'s own credential store, not here; D14).
- **Session logs:** `data/sessions/<YYYY-MM-DD>/<session_id>.json`. The agent writes incrementally (append and rewrite on each turn) to a shared volume, and `api/` lists and serves them.

```json
{
  "v": 1, "session_id": "…", "user_id": "me", "started_at": "…", "ended_at": "…",
  "config": {"llm": "gpt-6-luna", "tts_voice": "kaprao", "stt": "typhoon-asr-realtime"},
  "turns": [
    {"idx": 0, "user": {"final": "…", "interims": 0, "cancelled": false},
     "tool_calls": [{"server": "google_calendar", "tool": "list_events", "args": {}, "result_chars": 812, "ms": 640}],
     "pending_actions": [{"id": "…", "tool": "send_message", "state": "DONE", "decided_by": "voice|ui|timeout"}],
     "agent": {"text": "…", "interrupted": false},
     "latency_ms": {"asr": 410, "llm_ttft": 520, "tts_first": 330, "total": 1260}}
  ]
}
```

## 12. Repository layout

```
nano-voice-assistant/
├── agent/                     # uv project
│   ├── nano/
│   │   ├── main.py            # worker entry, AgentSession, PTT RPCs
│   │   ├── persona.py         # prompt + static profile
│   │   ├── stt/asr.py         # WS STT plugin for services/asr
│   │   ├── tts/thai_tokenizer.py
│   │   ├── mcp/               # loader, result shaping, elicitation
│   │   ├── gate/              # PendingAction state machine + tools
│   │   ├── ui_events.py       # nano.events emitter
│   │   └── session_log.py
│   ├── config/mcp_servers.yaml
│   └── tests/
├── api/                       # FastAPI (uv)
├── web/                       # Vite + React (pnpm)
├── services/asr-rs/           # speech recognition in Rust (uses the models of services/asr)
├── services/asr/              # the same for Docker
├── services/wayu-tts/         # local voice
├── services/workspace-mcp/    # pinned Google server
├── services/pc-control/       # Windows program for PC control (uv project)
├── services/host-stats/       # CPU and RAM of the Windows machine
├── desktop/                   # Tauri 2 app for Windows
├── infra/setup-native.ps1     # installs what the app needs; also livekit.yaml
├── infra/docker-compose.yml   # the alternative: the services in containers
├── docs/design.md
└── .env.example
```

**Environment (`.env.example`):** `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `OPENAI_API_KEY` (LLM), `PAXA_API_KEY` (TTS), `TOKENME_API_KEY` (optional fallback), `GOOGLE_CLIENT_SECRET_PATH`, `USER_GOOGLE_EMAIL` (both for `workspace-mcp`), `WORKSPACE_MCP_URL` (`http://127.0.0.1:8001/mcp`), `ASR_WS_URL`, `NANO_PC_TOKEN` and `NANO_PC_URL` (PC control, optional), `VITE_API_BASE_URL` (the web gets the LiveKit URL from the `POST /token` response, so there is no `VITE_LIVEKIT_URL`).

## 13. Spikes (do first)

| ID | Question | Pass criterion | If it fails |
|---|---|---|---|
| S1 | Do Google's official MCP servers (Calendar, Gmail, People) work with a personal @gmail.com account? Can an `elicitation_callback` on a subclassed `MCPServerHTTP` receive and answer Google's approval requests? | List events, search mail, and a send-to-self that elicits and is answered from code | Use `workspace-mcp` (streamable-http, `--tools gmail calendar`); the gate's wrapper path covers writes |
| S2 | Paxa via TokenMe: are `response_format="pcm"`, `sample_rate`, and `language` passed through? What is the time to first byte for a 1-clause Thai request, and how does `kaprao` sound on mixed Thai/English? | TTFB ≤ 400 ms, natural mixed reading | Use `mp3` decode; consider Paxa direct WS earlier |
| S3 | DeepSeek V4.1 Flash via TokenMe: tool-call reliability on our ~10 tools, how to disable thinking, and time to first token from Thailand | Correct tool choice on a scripted set, TTFT ≤ 600 ms | Tune the prompt or schemas. LLM swap only by the user's decision |
| S4 | Typhoon streaming-115M in Docker on the RTX 4050 (fp32, NeMo from source): finalize latency after `commit`, and Thai accuracy on our phrases | Finalize ≤ 500 ms, usable transcripts | Try 80/1040 ms chunks or nemotron-0.6b |
| S5 | Manual turns: does `commit_user_turn()` with our plugin's flush produce the final transcript promptly (`stt_flush_duration` tuned)? Does `start_turn` reliably interrupt TTS? | End-to-end PTT turn works with no extra delay | Adjust the plugin's flush handling |

### 13.1 Spike results (2026-12-06/07)

Details are in `docs/spikes/`.

| ID | Result | Consequence |
|---|---|---|
| S1 | **Partial pass** ([S1-google-mcp.md](spikes/S1-google-mcp.md)); resolved by S1b below. Calendar (9 tools) and People (3) work with a personal account; the People URL is `https://people.googleapis.com/mcp/v1`. Google sends **no elicitation**. **Gmail returns only mail you sent** (`omittedContent: DATA_PROTECTION_POLICY` hides all received mail) | You chose Option B (`workspace-mcp`) |
| S1b | `workspace-mcp` 2.8.0: received mail visible (10 of 10 inbox messages from 7 senders), calendar, contacts and `list_calendars` work; mail search 0.56–1.26 s, calendar 0.5 s, contacts 0.3–0.7 s; no elicitation | **Pass** ([S1b-workspace-mcp.md](spikes/S1b-workspace-mcp.md)): D11 revised, OAuth moves out of `api/` (§6, §8) |
| S2 | **Fail** via TokenMe: TTFB median 2.3 s. **S2b pass** calling Paxa directly: median ~100 ms over WS or HTTP stream. Mixed-reading check pending your listening | D8 revised to direct Paxa WebSocket (done). Free tier limits 10 requests/min, 1 concurrent |
| S3 | DeepSeek via TokenMe: 9/10 tools, TTFT 2.4 s → **fail**. S3b: `gpt-6-luna` 9/10 at 643 ms → **pass** | D7 revised to `gpt-6-luna` (done, you decided) |
| S3c | `gpt-6-luna` effort none, low and medium × a spoken filler: `none` and `low` equal (you chose `low` on Responses); the filler gets the first word out at ~0.5 s with no loss in tool choice; cost ≈ $0.15–0.20 per 1,000 tool turns | Filler instruction adopted (§5.1, §5.3) |
| S4 | **Pass:** finalize 8–84 ms; `latency_ms=1040` gives 0 % CER on synthetic phrases | D6 uses 1040 ms. Human-voice recordings would confirm the CER |
| S5 | Mechanics **pass** (full transcripts; barge-in audio stops in 40–60 ms). Latency: median 2.6 s with the v1 agent (`gpt-6-luna` Responses `low` + direct Paxa + tools; 8.5 s originally) | Four agent bugs fixed (§5.1, §5.2). Target 1.5 s not yet met |

## 14. Testing

- **Agent behaviour (pytest, LiveKit test harness, text mode, MCP mocked):**
  - Tool selection for scripted Thai requests, **repeated several times per case** (S3c: the create-event case flips between `create_event` and `suggest_time`).
  - A filler phrase is spoken before each tool call.
  - **The gate invariant:** writes never execute without confirm, and they expire, cancel, and replace correctly.
  - Recipient lookup is used instead of dictated addresses.
  - Replies are short Thai ending with ครับ (LLM judge).
- **Unit tests:** Thai splitter (boundaries, min/max, mixed English), Typhoon plugin against a fake WS server (interim/final, flush, reconnect), ASR server protocol with a stand-in model, MCP loader (allowed tools, result trimming, write wrapping), session-log writer.
- **Manual:** voice smoke checklist per release, and the latency overlay checked against §5.5.

## 15. Risks

| Risk | Mitigation |
|---|---|
| ASR errors cause misunderstandings | Short confirm readbacks, lookup-based entities |
| Google's official MCP hides received mail for a personal account (S1) | Resolved: `workspace-mcp` is used instead (S1b). New risks: it is a community package with frequent releases (pin the version), it has no authentication in single-user mode (localhost only), and it applies no data-protection filter (mail text is untrusted input) |
| Google REST policy change (Feb 1, 2027) for direct-REST agents | **Now live:** `workspace-mcp` calls the Gmail/Calendar/People REST APIs on your own OAuth client. Mitigation: single user within standard quotas; pinned `workspace-mcp` version. Unverified whether the Feb 2027 policy applies to a personal Desktop OAuth client |
| The NeMo-from-source build is fragile | Only needed once, to convert the models: `data/models/` holds the result, so keep a copy |
| TTS latency through TokenMe (2.3 s) missed the 1.5 s target | **Realized and fixed:** direct Paxa WebSocket (~100 ms). The TTS sits behind LiveKit's interface |
| Paxa free tier (10 requests/min, 1 concurrent) limits replies per minute | A paid plan, fewer/larger clauses, a spoken apology on `rate_limited` (`retry_after` is in the error) |
| Tools on `gpt-6-luna` with any reasoning effort above `none` work only on the Responses API | Resolved: the agent uses the Responses API with `low` effort (S3c), set in `make_llm` and covered by tests |
| An unofficial upstream ASR repo (personal GitHub account) | Vendor it at a pinned commit and keep a local copy |
| The LLM confirms on an ambiguous "yes" | The confirm card shows exact details, actions expire in 60 s, and gate tests cover it |

## 16. Roadmap

- **v1:** everything above (Calendar + Gmail + People lookup).
- **v1.1:** Drive (search, summarize a doc), hands-free VAD mode (Silero, tuned silence; optionally A/B LiveKit turn detector `v1` on Thai). Paxa direct WebSocket TTS is already in v1.
- **Later:** more MCP servers through config (router and handoffs past ~12 tools), cross-session memory, wake word, remote access (TLS, TURN, auth).

## 17. References

- Typhoon ASR: https://docs.opentyphoon.ai/en/asr/ · https://huggingface.co/typhoon-ai/typhoon-asr-realtime
- OpenAI models: https://platform.openai.com/docs/models
- Paxa TTS voices and API: https://paxalabs.com/docs/text-to-speech
- LiveKit manual turns: https://docs.livekit.io/agents/logic/turns/ · turn detector languages (no Thai): https://docs.livekit.io/agents/logic/turns/turn-detector/ · MCP: https://docs.livekit.io/agents/logic/tools/mcp/ · Agents UI: https://docs.livekit.io/frontends/agents-ui/
- Google Workspace MCP: https://developers.google.com/workspace/guides/configure-mcp-servers · tool list: https://developers.google.com/workspace/guides/mcp-server-tools.md.txt · policy: https://workspaceupdates.googleblog.com/2026/11/mcp-servers-cli-standardized-usage-tiers-now-available.html
- Fallback MCP server: https://github.com/taylorwilsdon/google_workspace_mcp

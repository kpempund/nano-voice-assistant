# Desktop 3: LiveKit, Agent, API and Google Without Docker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything except Wayu runs as Windows processes started by Nano, so Paxa users no longer need Docker.

**Architecture:** The same programs at the same versions and ports, started by the supervisor from locked `uv` environments and one downloaded LiveKit binary. Code changes are limited to what assumed Linux or container paths.

**Tech Stack:** `uv` (Python 3.12), `livekit-server` 1.13.11 for Windows, `workspace-mcp` 2.8.0.

**Spec:** [2026-12-28-desktop-app-design.md](../specs/2026-12-28-desktop-app-design.md) §3, §7. Needs plans 1 and 2.

## Global Constraints

- Versions stay: LiveKit 1.13.11, `workspace-mcp==2.8.0`, both `uv.lock` files unchanged.
- Every port on `127.0.0.1`: 7880, 7881, 7882/udp, 8000, 8001, 8002, 8080, 8081, 8090, 8091.
- `OPENAI_API_KEY` and `CLAUDE_CODE_OAUTH_TOKEN` reach only the agent; `PAXA_API_KEY` the agent and the API (voice samples), as today.
- Do not delete Docker volumes or images, or anything in `~/.google_workspace_mcp`. The user decides that at the end.

## Review Focus

1. The containers still run from an earlier start: Nano must not end up half native, half Docker. → Task 3
2. The Google sign-in survives the move, with no new consent. → Task 2
3. The Claude Code model on Windows sees none of the user's own settings, hooks or tools. → Task 1
4. The API key of one service in another's environment. → Task 3
5. Thai text in logs and files under a non-UTF-8 Windows code page. → Task 1

---

### Task 1: Agent and API on Windows

**Files:**
- Modify: whatever the tests show, in `agent/nano/` and `api/nano_api/`
- Test: `agent/tests/test_claude_code_llm.py`, `agent/tests/test_session_log.py`

- [ ] **Step 1: Failing or missing tests.**
  - `locked_options(...)` still has `setting_sources == []`, `strict_mcp_config is True`, `tools == []`; and its `env` sets `CLAUDE_CONFIG_DIR` to a Nano-owned folder (`data/claude`), so the user's own `~/.claude` is not read. In the container that folder was empty.
  - A session log with Thai text written with `PYTHONUTF8=0` reads back identical.
- [ ] **Step 2:** Run in parallel `uv run --project agent pytest agent -q` and `uv run --project api pytest api -q` on Windows. Expected: only the new Claude test fails; list anything else.
- [ ] **Step 3:** Fix each failure at its cause. Do not skip tests on Windows.
- [ ] **Step 4:** Run both again. Expected: pass.
- [ ] **Step 5: Check by hand:** stop only the `agent` container, run `uv run --project agent python -m nano.main start`, and do one turn each with OpenAI, Claude Code and a PC task. Expected: all answer.
- [ ] **Step 6: Commit** `fix(agent): run natively on Windows`

### Task 2: LiveKit and Google as local programs

**Files:**
- Create: `services/workspace-mcp/{pyproject.toml,uv.lock}`, `infra/setup-native.ps1`, `infra/import-google-login.ps1`
- Modify: `services/workspace-mcp/README.md`

- [ ] **Step 1: `setup-native.ps1`,** safe to run again:
  - downloads `livekit_1.13.11_windows_amd64.zip` and `checksums.txt` from the GitHub release `v1.13.11`, **checks the SHA-256**, and extracts `livekit-server.exe` to `data/bin/`. A mismatch deletes the download and stops;
  - runs `uv sync --frozen --no-dev` for `agent`, `api`, `services/workspace-mcp` and `services/pc-control`;
  - runs `cargo build --release` for `services/asr-rs`, and `export-model.ps1` if a model is missing.
  It writes models, binaries and logins under the data home (`-DataHome`, default this checkout).
- [ ] **Step 2:** Run it twice. Expected: the second run downloads nothing and exits 0. Then corrupt the zip's expected hash in a copy of the script. Expected: it stops and leaves no exe.
- [ ] **Step 3: `import-google-login.ps1`:** copies `credentials/` from the `infra_google-creds` volume, mounted read-only, to `data/google/credentials/`. It refuses to overwrite existing files and prints only how many it copied. `~/.google_workspace_mcp` on this PC holds a different, older login: leave it alone.
- [ ] **Step 4: Check by hand:** stop the `workspace-mcp` container and start the native one with `WORKSPACE_MCP_HOST=127.0.0.1`, `WORKSPACE_MCP_PORT=8001`, `WORKSPACE_MCP_CREDENTIALS_DIR=<home>/data/google/credentials`, the other values from `infra/docker-compose.yml`, and the arguments from `services/workspace-mcp/Dockerfile`. Expected: the Connections page shows the account without a new consent. Start a second copy: it must fail rather than move to another port; if it moves, set `WORKSPACE_MCP_PORT_FALLBACK_COUNT=0`.
- [ ] **Step 5: Commit** `feat(infra): native LiveKit and workspace-mcp`

### Task 3: Nano starts them all

**Files:**
- Modify: `desktop/src-tauri/src/{services.rs,lib.rs}`
- Test: `desktop/src-tauri/src/services.rs`

**Interfaces:**
- Consumes: `Service`, `Supervisor` (plan 1 Task 7).
- Produces: `fn read_env(path: &Path) -> HashMap<String, String>` (same rules as python-dotenv for the forms in `.env.example`); `fn containers_running() -> Vec<String>`.

| Service | Command (from `home`) | Port | Needs |
|---|---|---|---|
| `livekit` | `data/bin/livekit-server.exe --dev --bind 127.0.0.1 --node-ip 127.0.0.1` | 7880 | |
| `workspace-mcp` | its `.venv/Scripts/workspace-mcp.exe` + Dockerfile arguments | 8001 | |
| `api` | `api/.venv/Scripts/python.exe -m uvicorn nano_api.app:app --host 127.0.0.1 --port 8080` | 8080 | |
| `agent` | `agent/.venv/Scripts/python.exe -m nano.main start` | 8081 | 7880, 8080 |

Extra environment: `api` gets `HOST_STATS_URL=http://127.0.0.1:8090/` and `GOOGLE_CREDS_DIR=<home>/data/google/credentials`; every Python service gets `PYTHONUTF8=1`; `agent` and `api` get `SESSIONS_DIR`, and `api` gets `NANO_DB_PATH`, in the data home; `agent` gets the values of `.env` except `LIVEKIT_URL`, `ASR_WS_URL` and other addresses, which keep their `127.0.0.1` defaults.

- [ ] **Step 1: Failing tests.**
  - `services(home)` has exactly the table's rows plus `asr`, `pc-control`, `host-stats`, with those ports and needs.
  - With a `.env` holding all three keys, no service except `agent` has any of them in `env`, except `PAXA_API_KEY` in `api`; and children do not inherit them from Nano.
  - `read_env`: comments, empty values, quoted values, a value containing `=`.
- [ ] **Step 2:** Run the Rust tests. Expected: fail. Implement. Run again. Expected: pass.
- [ ] **Step 3:** At start, if any of `infra-livekit-1`, `infra-agent-1`, `infra-api-1`, `infra-workspace-mcp-1` runs, ask once: "Nano's Docker services are running. Stop them and use the built-in ones?" Yes stops these four and keeps their volumes. No uses all of them and starts none natively. If Docker is not running, do not ask.
- [ ] **Step 4:** `wayu-tts` stays a container started by hand until plan 4.
- [ ] **Step 5: Check by hand:** `Get-NetTCPConnection -State Listen` and `Get-NetUDPEndpoint` for the ports above. Expected: `127.0.0.1` only. If LiveKit opens UDP on every address, record it and add a config file with the loopback interface only. Windows must not show a firewall prompt.
- [ ] **Step 6: Commit** `feat(desktop): run Nano's services without Docker`

### Task 4: Measure and document

**Files:** Modify: `README.md`, `docs/design.md` (D4, D5, §4, §12), `docs/spikes/S9-desktop.md`

- [ ] **Step 1:** With Docker Desktop closed and Paxa selected: reboot, then calendar, email draft, PC task, sleep and wake, Quit. Expected: all work, and no Nano process is left after Quit.
- [ ] **Step 2:** Record from cold start to first answer, memory of all Nano processes (today the containers use about 5.5 GB together), and median `total_ms` of 20 turns against 20 on Docker. Expected: not higher by more than 100 ms.
- [ ] **Step 3:** Rewrite the README's "Run" section: `infra/setup-native.ps1` once, then the installer. Docker compose moves to "Alternative". **Commit** `docs: running Nano without Docker`

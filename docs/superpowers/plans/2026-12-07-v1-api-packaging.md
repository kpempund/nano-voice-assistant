# Nano v1 — Plan B: API and Packaging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `api/` (FastAPI) and package the whole stack in docker compose. `api/` serves:
- LiveKit tokens
- settings
- session history
- Google connection status, consent link and disconnect
- MCP server status
- aggregated health

**Architecture:** `api/` is a small FastAPI app built by `create_app(settings)`, with one router per concern. It talks to:
- LiveKit (JWT signing)
- SQLite (settings)
- the shared `data/sessions` folder (read-only)
- `workspace-mcp` through an MCP client (status probe, tool listing)
- the `google-creds` volume (disconnect)
- each service for health

The agent reads the display name from `GET /settings` at session start. Compose runs livekit, asr, workspace-mcp, agent and api, all published on `127.0.0.1` only.

**Tech Stack:** Python 3.12, `uv`, FastAPI, uvicorn, `livekit-api`, `mcp` (client), `httpx`, `websockets`, `pyyaml`, sqlite3 (stdlib), pytest + pytest-asyncio; Docker compose.

**Spec:** `docs/design.md` (§4, §4.1, §8, §10 Connections/Settings/History, §11, §12, D14, D19, D21). Plan A, `docs/superpowers/plans/2026-12-07-v1-agent-core.md`, produced the session-log format (`agent/nano/session_log.py`) and the MCP config (`agent/config/mcp_servers.yaml`).

**Decisions made for this plan:**
- **Google Disconnect (your choice):** it deletes the local `workspace-mcp` credential file.
- **Settings (your choice):** they live in SQLite as key-value pairs, and the agent reads the display name from the api.
- **Localhost-only token** is enforced by publishing the api on `127.0.0.1:8080`. A client-IP check would see the Docker bridge IP in compose, so it can't be used.
- **The agent runs with `network_mode: "service:livekit"`.** LiveKit runs with `--node-ip 127.0.0.1`, so WebRTC media from a separate agent container would target that container's own loopback. Sharing LiveKit's network namespace makes `127.0.0.1` correct for both the browser and the agent.

## Global Constraints

- Python `>=3.12,<3.13`; `api/` is its own uv project (`name = "nano-api"`, package `nano_api`); run with `cd api && uv run …`. Agent changes stay in `agent/` (`cd agent && uv run pytest -q`).
- api port **8080**, published as `"127.0.0.1:8080:8080"`; CORS allows only `WEB_ORIGIN` (default `http://localhost:5173`).
- Env (api): `LIVEKIT_API_KEY` (default `devkey`), `LIVEKIT_API_SECRET` (default `secret`), `LIVEKIT_PUBLIC_URL` (default `ws://localhost:7880`), `LIVEKIT_HTTP_URL` (default `http://127.0.0.1:7880`), `AGENT_HEALTH_URL` (default `http://127.0.0.1:8081/`), `ASR_WS_URL` (default `ws://127.0.0.1:8000/v1/realtime`), `WORKSPACE_MCP_URL` (default `http://127.0.0.1:8001/mcp`), `MCP_CONFIG_PATH` (default `<repo>/agent/config/mcp_servers.yaml`), `SESSIONS_DIR` (default `<repo>/data/sessions`), `NANO_DB_PATH` (default `<repo>/data/nano.db`), `GOOGLE_CREDS_DIR` (default `~/.google_workspace_mcp/credentials`), `WEB_ORIGIN`.
- Response shapes (exact keys):
  - `GET /healthz` → `{"ok": true}`
  - `POST /token` → `{"url", "token", "room", "identity"}`; identity `"me"`, room `"nano-" + 8 hex`, TTL 6 h, grants `room_join`, `room`, `can_publish`, `can_subscribe`, `can_publish_data`
  - `GET /settings` → `{"ptt_key": "Ctrl+Space", "latency_overlay": false, "display_name": ""}` (defaults); `PUT /settings` takes a partial body of the same keys and returns the full settings
  - `GET /sessions?limit=50` (1–200) → `{"sessions": [{"session_id", "date", "started_at", "ended_at", "duration_s", "turns", "tools"}]}` newest first; `GET /sessions/{session_id}` → the session JSON as stored
  - `GET /connections/google[?refresh=true]` → `{"connected", "email", "consent_url", "detail"}`; `DELETE /connections/google` → same shape plus `"note"`
  - `GET /connections/mcp` → `{"servers": [{"name", "url", "ok", "tools_allowed", "tools_available", "missing", "last_error"}]}`
  - `GET /health` → `{"components": {"livekit": {"ok", "detail"}, "agent": {…}, "asr": {…}, "google": {…}}}`
- Settings validation: `ptt_key` non-empty, ≤ 32 chars; `latency_overlay` bool; `display_name` ≤ 40 chars; unknown keys or wrong types → 422.
- Every outbound check (LiveKit, agent, ASR, MCP) has a **2 s** timeout, and they run concurrently; the Google probe result is cached **30 s**.
- Session ids must match `^[A-Za-z0-9_-]{1,64}$`; the api never reads outside `SESSIONS_DIR`.
- Never contact real Google in tests (fake MCP server only). Fixtures are synthetic (`example.com`, invented names). Never read or print `.env`, `secrets/` or real credential files.
- Stage explicit paths only; never `git add` `.superpowers/`. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No push.

## Review Focus

1. **Path traversal on session ids** (`../`, `..%2F`, absolute paths): 404, nothing read outside `SESSIONS_DIR`. Pinned in Task 4 (`test_rejects_traversal_ids`).
2. **A session file that isn't valid JSON or lacks keys** (hand-edited, truncated by a crash): the list skips it with a warning and the detail returns 409 `{"detail": "unreadable session"}`, never a 500. Pinned in Task 4 (`test_list_skips_broken_files`, `test_detail_of_broken_file_is_409`).
3. **`workspace-mcp` down or hanging:** `/connections/google`, `/connections/mcp` and `/health` answer within ~2 s with `ok`/`connected` false and a detail, not a hang or 500. Pinned in Task 5 (`test_status_when_mcp_down`) and Task 6 (`test_health_components_fail_fast`).
4. **Disconnect when nothing is connected, or twice:** 200 with `connected: false`, no error. Pinned in Task 5 (`test_disconnect_is_idempotent`).
5. **api unreachable when an agent session starts:** the agent falls back to `USER_DISPLAY_NAME` within about 1 s and the session starts normally. Pinned in Task 7 (`test_display_name_falls_back_when_api_down`).

---

### Task 1: api scaffold

**Files:**
- Create: `api/pyproject.toml`, `api/nano_api/__init__.py`, `api/nano_api/config.py`, `api/nano_api/app.py`, `api/tests/__init__.py`, `api/tests/conftest.py`, `api/tests/test_app.py`
- Modify: `.gitignore` (add `api/.venv/`)

**Interfaces:**
- Produces:
  ```python
  # nano_api/config.py
  @dataclass(frozen=True)
  class ApiSettings:
      livekit_api_key: str = "devkey"; livekit_api_secret: str = "secret"
      livekit_public_url: str = "ws://localhost:7880"; livekit_http_url: str = "http://127.0.0.1:7880"
      agent_health_url: str = "http://127.0.0.1:8081/"; asr_ws_url: str = "ws://127.0.0.1:8000/v1/realtime"
      workspace_mcp_url: str = "http://127.0.0.1:8001/mcp"
      mcp_config_path: str = str(REPO_ROOT / "agent" / "config" / "mcp_servers.yaml")
      sessions_dir: str = str(REPO_ROOT / "data" / "sessions"); db_path: str = str(REPO_ROOT / "data" / "nano.db")
      google_creds_dir: str = str(Path.home() / ".google_workspace_mcp" / "credentials")
      web_origin: str = "http://localhost:5173"
  def load_api_settings(env: Mapping[str, str] | None = None) -> ApiSettings   # env names = field names upper-cased; None → os.environ
  # nano_api/app.py
  def create_app(settings: ApiSettings | None = None) -> FastAPI   # stores settings on app.state.settings; CORS for web_origin; GET /healthz
  app = create_app()   # for uvicorn nano_api.app:app
  ```
  `tests/conftest.py` provides `settings(tmp_path)` (an `ApiSettings` whose sessions_dir, db_path, google_creds_dir are under `tmp_path`) and `client(settings)` (a `fastapi.testclient.TestClient(create_app(settings))`).

- [ ] **Step 1: Create the uv project.** Dependencies: `fastapi`, `uvicorn[standard]`, `livekit-api`, `mcp`, `httpx`, `websockets`, `pyyaml`. Dev group: `pytest`, `pytest-asyncio`. Copy the pytest options `asyncio_mode = "auto"` and the `integration` marker from `agent/pyproject.toml`.
- [ ] **Step 2: Write failing tests:**
  - `test_healthz` → 200 `{"ok": true}`.
  - `test_cors_allows_web_origin_only`: an OPTIONS preflight with `Origin: http://localhost:5173` gets `access-control-allow-origin` set to it; with `Origin: http://evil.example` the header is absent.
  - `test_settings_from_env`: `load_api_settings({"LIVEKIT_PUBLIC_URL": "ws://x:1", "SESSIONS_DIR": "/s"})` sets both fields and leaves the defaults.
- [ ] **Step 3: Run** `cd api && uv run pytest -q`. Expected: FAIL.
- [ ] **Step 4: Implement** `config.py` (no `.env` loading; compose passes env) and `app.py`.
- [ ] **Step 5: Run.** Expected: PASS.
- [ ] **Step 6: Commit** `feat(api): FastAPI scaffold, settings, CORS`.

---

### Task 2: LiveKit token

**Files:**
- Create: `api/nano_api/routes/__init__.py`, `api/nano_api/routes/token.py`
- Modify: `api/nano_api/app.py` (include router)
- Test: `api/tests/test_token.py`

**Interfaces:**
- Consumes: `ApiSettings` (Task 1).
- Produces: `POST /token` (shape in Global Constraints); `def mint_token(settings: ApiSettings, *, room: str, identity: str = "me", ttl: timedelta = timedelta(hours=6)) -> str`.

- [ ] **Step 1: Write failing tests.** Decode the JWT with `livekit.api.TokenVerifier(key, secret)` (or `jwt` from the livekit dependency):
  - `test_token_shape`: 200, `url == settings.livekit_public_url`, `identity == "me"`, `room` matches `^nano-[0-9a-f]{8}$`.
  - `test_token_grants`: the decoded token has `video.roomJoin` true, `video.room == room`, and `canPublish`, `canSubscribe`, `canPublishData` true; `exp - nbf` (or `exp - iat`) is 6 h ± 60 s; it verifies with the configured secret.
  - `test_each_call_gets_a_new_room`: two calls give two different rooms.
- [ ] **Step 2: Run** `uv run pytest tests/test_token.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** with `livekit.api.AccessToken(key, secret).with_identity(...).with_grants(VideoGrants(...)).with_ttl(...)`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): POST /token (LiveKit JWT, new room per connect)`.

---

### Task 3: Settings in SQLite

**Files:**
- Create: `api/nano_api/settings_store.py`, `api/nano_api/routes/settings.py`
- Modify: `api/nano_api/app.py`
- Test: `api/tests/test_settings.py`

**Interfaces:**
- Produces:
  ```python
  DEFAULTS = {"ptt_key": "Ctrl+Space", "latency_overlay": False, "display_name": ""}
  class SettingsStore:
      def __init__(self, db_path: str) -> None        # creates parent dir and table `settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)`; values stored as JSON
      def get_all(self) -> dict                        # DEFAULTS overlaid with stored values
      def update(self, changes: dict) -> dict          # validated changes only; returns get_all()
  ```
  The routes use a pydantic model `SettingsPatch(ptt_key: str | None, latency_overlay: bool | None, display_name: str | None)` with `extra="forbid"`, strict types, and the length limits from Global Constraints. `PUT` applies only the fields that were sent.

- [ ] **Step 1: Write failing tests:**
  - `test_defaults` → GET returns `DEFAULTS`.
  - `test_partial_update_persists`: PUT `{"display_name": "ต้น"}` returns full settings with that name. A **new** `TestClient` on the same db path still returns it.
  - `test_rejects_unknown_key` → PUT `{"theme": "light"}` gives 422.
  - `test_rejects_wrong_types_and_lengths`: `{"latency_overlay": "yes"}`, `{"ptt_key": ""}`, `{"ptt_key": "x" * 33}` and `{"display_name": "x" * 41}` each give 422 and leave the stored settings unchanged.
  - `test_thai_round_trip`: Thai text comes back byte-identical.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Open a new connection per call (`sqlite3.connect(db_path)`); there is no shared connection across threads.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): settings in SQLite (GET/PUT /settings)`.

---

### Task 4: Session history

**Files:**
- Create: `api/nano_api/sessions.py`, `api/nano_api/routes/sessions.py`, `api/tests/fixtures/sessions/2026-12-06/s-old.json`, `api/tests/fixtures/sessions/2026-12-07/s-new.json`
- Modify: `api/nano_api/app.py`
- Test: `api/tests/test_sessions.py`

**Interfaces:**
- Consumes: the session JSON written by `agent/nano/session_log.py` (keys `v, session_id, user_id, started_at, ended_at, config, turns[]` with `turns[].tool_calls[].tool`).
- Produces:
  ```python
  SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
  class UnreadableSession(Exception): ...
  def list_sessions(root: Path, *, limit: int = 50) -> list[dict]   # summaries, newest started_at first; skips unreadable files (logs a warning)
  def read_session(root: Path, session_id: str) -> dict             # FileNotFoundError if absent or invalid id; UnreadableSession if not valid JSON / missing keys
  ```
  Summary fields:
  - `session_id`
  - `date`: the folder name
  - `started_at`
  - `ended_at`: may be null
  - `duration_s`: an int; null while `ended_at` is null
  - `turns`: the number of turns
  - `tools`: sorted unique tool names

  Files are found with `root.glob(f"*/{session_id}.json")`, and only after the id passes the regex. The resolved path must stay under `root.resolve()`.

- [ ] **Step 1: Write the fixtures.** Two synthetic sessions in the §11 shape:
  - **`s-new`:** 2 turns, tool calls `get_events` and `search_contacts`, one pending action DONE, `ended_at` 95 s after `started_at`.
  - **`s-old`:** 1 turn, no tools, `ended_at: null`.

  Use `example.com` addresses only.
- [ ] **Step 2: Write failing tests.** The fixtures are copied into `tmp_path` and `SESSIONS_DIR` points there:
  - `test_list_newest_first`: ids `["s-new", "s-old"]`. The first summary equals `{"session_id": "s-new", "date": "2026-12-07", "started_at": …, "ended_at": …, "duration_s": 95, "turns": 2, "tools": ["get_events", "search_contacts"]}`. `s-old` has `duration_s` None.
  - `test_limit`: `?limit=1` gives only `s-new`; `?limit=0` and `?limit=201` give 422.
  - `test_detail_returns_stored_json`: equals the fixture file content.
  - `test_unknown_id_404`.
  - `test_rejects_traversal_ids`: `GET /sessions/..%2F..%2Fsecrets`, `/sessions/%2E%2E`, `/sessions/a.b` and a 65-char id all give 404 (or 422 for the path converter), never 200. A file planted at `tmp_path/outside.json` is never returned.
  - `test_list_skips_broken_files`: `2026-12-07/bad.json` containing `{"v":1,` is absent from the list, and the other two remain.
  - `test_detail_of_broken_file_is_409` → `{"detail": "unreadable session"}`.
  - `test_missing_dir_is_empty`: a nonexistent `SESSIONS_DIR` gives `{"sessions": []}`.
- [ ] **Step 3: Run.** Expected: FAIL.
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run.** Expected: PASS.
- [ ] **Step 6: Commit** `feat(api): session history list and detail`.

---

### Task 5: Google connection

**Files:**
- Create:
  - `api/nano_api/mcp_probe.py`
  - `api/nano_api/google.py`
  - `api/nano_api/routes/connections.py`
  - `api/tests/fakes/__init__.py`
  - `api/tests/fakes/workspace_mcp.py`
- Modify: `api/nano_api/app.py`, `api/tests/conftest.py` (add the uvicorn `serve_app` helper; copy the pattern from `agent/tests/conftest.py`)
- Test: `api/tests/test_mcp_probe.py`, `api/tests/test_google.py`

**Interfaces:**
- Consumes: `ApiSettings` (Task 1).
- Produces:
  ```python
  # nano_api/mcp_probe.py
  class ProbeError(Exception): ...
  async def list_tool_names(url: str, *, timeout_s: float = 2.0) -> list[str]
  async def call_tool_text(url: str, name: str, args: dict, *, timeout_s: float = 2.0) -> tuple[str, bool]   # (joined text, is_error)
  # nano_api/google.py
  AUTH_MARKER = "ACTION REQUIRED: Google Authentication"
  PROBE_TOOL = "list_calendars"
  CACHE_TTL_S = 30.0
  @dataclass
  class GoogleStatus:
      connected: bool; email: str | None; consent_url: str | None; detail: str
  class GoogleConnection:
      def __init__(self, *, mcp_url: str, creds_dir: Path, clock: Callable[[], float] = time.monotonic) -> None
      async def status(self, *, refresh: bool = False) -> GoogleStatus
      def disconnect(self) -> GoogleStatus      # deletes creds_dir/*.json; clears the cache; returns connected False
  ```
  `ProbeError` wraps every transport failure and timeout; use `mcp.client.streamable_http.streamable_http_client` + `ClientSession` under `asyncio.timeout`.
  - **Email:** the stem of the single `*.json` file in `creds_dir`. With several files, take the newest by mtime. With none, `None`.
  - **Status:**
    - No credential file → `connected False`, detail `"not signed in"`. Still probe so `consent_url` gets filled.
    - The probe's text contains `AUTH_MARKER` → `connected False`, `consent_url` = the first `https://accounts.google.com/…` URL in the text, detail `"authorization required"`.
    - `ProbeError` → `connected False`, detail `"workspace-mcp unreachable: …"`.
    - Otherwise → `connected True`, detail `"ok"`.

    Results are cached for `CACHE_TTL_S` unless `refresh`.
  - **DELETE response:** adds `"note": "Open sessions may keep working until workspace-mcp restarts."`. `workspace-mcp` keeps per-MCP-session credentials in memory (`auth/google_auth.py`, OAuth 2.1 session store), so the file deletion takes full effect on new sessions.

- [ ] **Step 1: Write the fake server** with `mcp.server.mcpserver.MCPServer`:
  - **`list_calendars(user_google_email: str = "")`:** returns `"Successfully listed 1 calendars"` when a module flag `AUTHORIZED` is true. Otherwise it returns the auth-required text: `**ACTION REQUIRED: Google Authentication Needed for Google Calendar for 'user@example.com'**` plus `Authorization URL: https://accounts.google.com/o/oauth2/auth?client_id=x&state=y`.
  - **Two more tools**, `get_events` and `search_contacts`, for Task 6.
  - **`build_app()`:** returns the app.
- [ ] **Step 2: Write failing tests:**
  - `test_list_tool_names` against the fake.
  - `test_call_tool_text`.
  - `test_probe_error_on_closed_port`: raised within 2.5 s.
  - `test_status_connected`: a creds file `user@example.com.json` plus `AUTHORIZED=True` → `{"connected": true, "email": "user@example.com", "consent_url": null, "detail": "ok"}`.
  - `test_status_needs_auth`: `AUTHORIZED=False` → connected false, and `consent_url` starts with `https://accounts.google.com/`.
  - `test_status_cached_30s`: with a fake clock, the second call within 30 s doesn't hit the server (count calls in the fake). `?refresh=true` does.
  - `test_status_when_mcp_down`: a closed port → connected false, detail starts with `workspace-mcp unreachable`, response within 2.5 s.
  - `test_disconnect_deletes_credentials`: the file is gone, the response has `connected: false`, `note`, and the email is null.
  - `test_disconnect_is_idempotent`: a second DELETE → 200, same shape.
- [ ] **Step 3: Run.** Expected: FAIL.
- [ ] **Step 4: Implement.** The routes hold one `GoogleConnection` on `app.state`.
- [ ] **Step 5: Run.** Expected: PASS.
- [ ] **Step 6: Commit** `feat(api): Google connection status, consent link, disconnect`.

---

### Task 6: MCP server status and health

**Files:**
- Create: `api/nano_api/mcp_status.py`, `api/nano_api/health.py`, `api/nano_api/routes/health.py`
- Modify: `api/nano_api/routes/connections.py` (add `GET /connections/mcp`), `api/nano_api/app.py`
- Test: `api/tests/test_mcp_status.py`, `api/tests/test_health.py`

**Interfaces:**
- Consumes: `list_tool_names`, `ProbeError` (Task 5), `GoogleConnection.status` (Task 5).
- Produces:
  ```python
  # nano_api/mcp_status.py
  def load_servers(path: Path, env: Mapping[str, str]) -> list[dict]   # [{"name","url","allowed": [tool,…]}]; ${VAR:-default} substitution like agent/nano/mcp/config.py
  async def server_status(server: dict) -> dict    # {"name","url","ok","tools_allowed","tools_available","missing","last_error"}
  # nano_api/health.py
  Check = Callable[[], Awaitable[tuple[bool, str]]]
  async def check_livekit(url: str) -> tuple[bool, str]   # GET url → 200 and body "OK"
  async def check_agent(url: str) -> tuple[bool, str]     # GET → 200
  async def check_asr(ws_url: str) -> tuple[bool, str]    # WS connect + first message is session.created → (True, "reachable")
  async def gather_health(checks: dict[str, Check], *, timeout_s: float = 2.0) -> dict   # {"components": {name: {"ok", "detail"}}}, concurrent; a timeout → ok False, detail "timeout"
  ```
  - **`tools_allowed`:** the number of allowed tools in the config.
  - **`tools_available`:** how many of them the server lists.
  - **`missing`:** the allowed tools the server doesn't list, sorted.
  - **`ok`:** true when the listing succeeded and `missing` is empty.

  The health route builds `checks` from the settings: `livekit`, `agent`, `asr`, and `google`. The `google` check uses `GoogleConnection.status()` (cached), mapping `connected` to ok and `detail` to detail. The ASR check means *reachable*; the agent reports model readiness in the room.
- [ ] **Step 1: Write failing tests:**
  - `test_load_servers_from_repo_config`: the repo YAML with `env={}` → one server `google` with 10 allowed tools.
  - `test_server_status_reports_missing`: the fake (3 tools) against a config allowing `get_events`, `search_contacts` and `send_gmail_message` → `tools_available 2`, `missing ["send_gmail_message"]`, `ok False`.
  - `test_server_status_down`: a closed port → `ok False`, `last_error` set, `tools_available 0`.
  - `test_gather_health_runs_concurrently`: three checks that each sleep 0.5 s finish in under 1 s.
  - `test_health_components_fail_fast`: a check that sleeps 5 s reports `{"ok": false, "detail": "timeout"}` within 2.5 s.
  - `test_check_livekit`: against a tiny aiohttp/uvicorn app returning `OK` → ok; 500 → not ok.
  - `test_check_asr`: use `agent/tests/fakes/typhoon_server.py`'s behaviour (copy the minimal session.created part into `api/tests/fakes/asr.py`) → `(True, "reachable")`; a closed port → False.
  - `test_health_route_shape`: `GET /health` with checks overridden via `app.state` has exactly the 4 component keys.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS, and the full api suite is green.
- [ ] **Step 5: Commit** `feat(api): MCP server status and aggregated health`.

---

### Task 7: Agent reads settings; agent image

**Files:**
- Create: `agent/nano/api_client.py`, `agent/Dockerfile`, `agent/.dockerignore`
- Modify: `agent/nano/config.py` (`api_url`), `agent/nano/main.py` (display name at session start), `.env.example` (`API_URL=`, `LIVEKIT_PUBLIC_URL=`, `WEB_ORIGIN=`)
- Test: `agent/tests/test_api_client.py`, `agent/tests/test_config.py`

**Interfaces:**
- Produces:
  - `Settings.api_url: str = "http://127.0.0.1:8080"` (env `API_URL`).
  - `async def fetch_display_name(api_url: str, fallback: str, *, timeout_s: float = 1.0) -> str`. It does `GET {api_url}/settings` and returns `display_name` if it is a non-empty str, else `fallback`. Any error or timeout returns `fallback` and logs at INFO.
  - `main.py`'s entrypoint calls it before building `NanoAgent` and passes `user_name=await fetch_display_name(s.api_url, s.user_display_name)`.

- [ ] **Step 1: Write failing tests:**
  - `test_display_name_from_api`: a tiny uvicorn app returns `{"display_name": "ต้น", …}` → `"ต้น"`.
  - `test_empty_name_uses_fallback`: `""` → the fallback.
  - `test_display_name_falls_back_when_api_down`: a closed port → the fallback, in under 1.5 s.
  - `test_api_url_setting`: the default, and an override through `API_URL`.
- [ ] **Step 2: Run** `cd agent && uv run pytest tests/test_api_client.py tests/test_config.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Use `httpx` if it is already importable in the agent env (it ships with `openai`); otherwise `aiohttp` from livekit-agents. Don't add a new dependency.
- [ ] **Step 4: Write `agent/Dockerfile`:**
  - Base image: `python:3.12-slim`.
  - Copy in the uv binary from `ghcr.io/astral-sh/uv:0.9` (pin the tag).
  - `WORKDIR /app`.
  - Copy `pyproject.toml uv.lock`, then `RUN uv sync --frozen --no-dev --no-install-project`.
  - Copy `nano/` and `config/`, then `RUN uv sync --frozen --no-dev`.
  - `CMD ["uv", "run", "--no-sync", "python", "-m", "nano.main", "start"]`.

  `.dockerignore` excludes `.venv`, `tests`, `spikes` and `__pycache__`.
- [ ] **Step 5: Verify:**
  - `docker build -t nano-agent ./agent` succeeds (start Docker Desktop if needed).
  - `docker run --rm nano-agent uv run --no-sync python -c "import nano.main"` exits 0.
  - `cd agent && uv run pytest -q` is all green.
- [ ] **Step 6: Commit** `feat(agent): display name from api settings; agent Dockerfile`.

---

### Task 8: Compose packaging and smoke check

**Files:**
- Create: `api/Dockerfile`, `api/.dockerignore`, `README.md` section "Run with docker compose" (create the root README if absent)
- Modify: `infra/docker-compose.yml`, `services/workspace-mcp/README.md` (the compose command now starts all services)

**Interfaces:**
- Consumes: the agent image (Task 7) and the api app (Tasks 1–6).

- [ ] **Step 1: Write `api/Dockerfile`.** It follows the same pattern as the agent image, with `EXPOSE 8080` and `CMD ["uv", "run", "--no-sync", "uvicorn", "nano_api.app:app", "--host", "0.0.0.0", "--port", "8080"]`.
- [ ] **Step 2: Add the `agent` service to `infra/docker-compose.yml`:**
  - `build: ../agent`
  - `network_mode: "service:livekit"`
  - `env_file: ../.env`
  - `environment`:
    - `LIVEKIT_URL=ws://127.0.0.1:7880`
    - `ASR_WS_URL=ws://asr:8000/v1/realtime`
    - `WORKSPACE_MCP_URL=http://workspace-mcp:8001/mcp`
    - `API_URL=http://api:8080`
    - `SESSIONS_DIR=/data/sessions`
  - `volumes: ../data:/data`
  - `depends_on: [livekit, asr, workspace-mcp]`
  - `restart: unless-stopped`
- [ ] **Step 3: Add the `api` service:**
  - `build: ../api`
  - `ports: "127.0.0.1:8080:8080"`
  - `environment` (explicit list; no `env_file`, so the api never sees the OpenAI or Paxa keys):
    - `LIVEKIT_API_KEY=${LIVEKIT_API_KEY:-devkey}`
    - `LIVEKIT_API_SECRET=${LIVEKIT_API_SECRET:-secret}`
    - `LIVEKIT_PUBLIC_URL=ws://localhost:7880`
    - `LIVEKIT_HTTP_URL=http://livekit:7880`
    - `AGENT_HEALTH_URL=http://livekit:8081/` (the agent shares LiveKit's network namespace)
    - `ASR_WS_URL=ws://asr:8000/v1/realtime`
    - `WORKSPACE_MCP_URL=http://workspace-mcp:8001/mcp`
    - `MCP_CONFIG_PATH=/config/mcp_servers.yaml`
    - `SESSIONS_DIR=/data/sessions`
    - `NANO_DB_PATH=/data/nano.db`
    - `GOOGLE_CREDS_DIR=/google-creds/credentials`
    - `WEB_ORIGIN=${WEB_ORIGIN:-http://localhost:5173}`
  - `volumes`: `../data:/data`, `../agent/config:/config:ro`, `google-creds:/google-creds`
  - `restart: unless-stopped`

  Add `restart: unless-stopped` to `workspace-mcp` too (a deferred Plan A item).
- [ ] **Step 4: Write the root README "Run with docker compose" section:**
  - The one command `docker compose --env-file .env -f infra/docker-compose.yml up -d --build`.
  - The required `.env` keys, including `USER_GOOGLE_EMAIL`.
  - The first-time Google consent (open Connections, or call `GET /connections/google` and open `consent_url`).
  - That all ports are bound to 127.0.0.1.
  - How to read logs.
- [ ] **Step 5: Smoke check.** This needs Docker Desktop, the GPU, `.env` with `USER_GOOGLE_EMAIL` and the Google consent.

  First, bring up the stack:
  1. `docker compose --env-file .env -f infra/docker-compose.yml up -d --build`. All 5 services must be running.
  2. `curl -s localhost:8080/healthz` → `{"ok":true}`.
  3. `curl -s -X POST localhost:8080/token` → has `token` and a `nano-…` room.
  4. `curl -s localhost:8080/health`. livekit, agent and asr must be ok once the ASR has loaded; poll for up to 3 min.

  Then check Google:
  - `curl -s "localhost:8080/connections/google?refresh=true"`.
  - If `connected` is false and `consent_url` is set, **stop and ask the user to open it once**, then re-check.
  - `GET /connections/mcp` → `ok true`, 10 of 10 tools.

  Then run a voice turn:
  - Run the S5 harness from the host against the compose stack: `cd agent && uv run python -m spikes.s5_ptt` with `LIVEKIT_URL=ws://localhost:7880`.
  - One voice turn must answer. This verifies WebRTC media to the containerised agent through `network_mode: service:livekit`.
  - Then `GET /sessions` lists that session.

  If `workspace-mcp` rejects the agent's `Host: workspace-mcp:8001` header, record the error. The fix is `WORKSPACE_MCP_HOST`/allowed-hosts config per the workspace-mcp README in the uv cache. Apply it, re-run, and note it in the README.

  Record only counts, statuses and timings, never mail or calendar content.
- [ ] **Step 6: Stop the stack** (`… down`; keep volumes) and commit `feat(infra): agent and api in compose; run docs`, with the smoke results in the commit body.

---

## Self-review notes (for the executor)

- **Spec deviations decided here:**
  - **Localhost guard:** design §4.1 says "localhost only" for `POST /token`. This is enforced by the 127.0.0.1 port binding, not by a client-IP check.
  - **Agent networking:** the agent shares LiveKit's network namespace.
  - **Connections page:** it shows the Google account email from the credential filename.
- **Left to Plan C:** every screen. Plan C consumes:
  - the endpoints above
  - the `nano.events` protocol from Plan A
  - the `last_health` resend on join
- **Treating `confirm_update` events as unordered** is a Plan C requirement (Plan A review note).

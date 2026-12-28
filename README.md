# Nano (นาโน)

Thai push-to-talk voice assistant built on LiveKit Agents, Typhoon or Paxa PoopeyASR, OpenAI Responses or Claude Code, Paxa or local Wayu TTS, and `workspace-mcp`.

## Desktop app

The main way to run Nano on Windows. It has its own window and tray icon, listens for Ctrl+Space in any app, and starts `pc-control` and `host-stats` itself, hidden. It restarts them if they stop, and ends them when you choose **Quit** in the tray. A port that already answers is used as it is.

Once:

```powershell
uv sync --project services/pc-control
pnpm --dir web install
pnpm --dir desktop install
```

Start the containers ([below](#run-with-docker-compose); the `web` one is not needed), then build and install the app:

```powershell
pnpm --dir desktop tauri build
desktop\src-tauri\target\release\bundle\nsis\Nano_0.1.0_x64-setup.exe
```

It installs for you only, without administrator rights. The installer holds the app, not the services: keep the checkout.

For development, `pnpm --dir desktop tauri dev`.

The app runs the services from the checkout it was built from, or from `NANO_HOME`. It reads `.env`, `secrets/` and `data/` there too, unless `NANO_DATA_HOME` names another checkout; set it when you build to make it the default. Logs are in `data/logs/`. The tray tooltip names a service that Nano gave up on, or that has not answered on its port for 60 s. The second one is left running, and the tooltip clears when it answers.

The browser still works, as described next.

## Run with docker compose

Start `livekit`, `asr`, `workspace-mcp`, `agent`, `api` and `web` with one command (the local voice, `wayu-tts`, is [started separately](#voice-paxa-or-wayu)):

```bash
docker compose --env-file .env -f infra/docker-compose.yml up -d --build
```

### Required `.env` keys

Copy `.env.example` to `.env` and fill in at least:

- `OPENAI_API_KEY` — OpenAI key used by the agent
- `PAXA_API_KEY` — Paxa TTS key used by the agent
- `USER_GOOGLE_EMAIL` — Google account email for `workspace-mcp`
- `GOOGLE_CLIENT_SECRET_PATH` — path to your Google OAuth client secret JSON (`secrets/google_client_secret.json`)

### Settings and Save

Changes on the Settings page are kept as a draft until you press **Save**. The running Nano then
uses them at once and keeps the conversation; if it is replying, it switches after that reply.
Microphone and speaker apply as soon as you choose them.

Under **Voice**, pick the engine (Paxa or the local Wayu) and one of its voices; **Listen** plays a sample before you save. A Paxa sample costs about 0.1 credit.

### Speech recognition: Typhoon or PoopeyASR

Settings → **Speech recognition** picks the recognizer. Both run on the CPU in the `asr`
service. PoopeyASR (by Paxa Labs, CC BY-SA 4.0) also takes boost words, such as names. Its
weights are gated: see `services/asr/README.md` for the one-time download. Only the chosen one is
kept in memory, so switching takes several seconds; the ASR status shows it as warming.

### AI model: OpenAI or Claude Code

Settings → **AI model** picks the provider and model. OpenAI (the default) uses `OPENAI_API_KEY`.

Claude Code runs the official Claude Code CLI inside the `agent` container on your own Claude plan. Sign in once: run `claude setup-token` on your machine, put the result in `.env` as `CLAUDE_CODE_OAUTH_TOKEN`, then recreate the agent (`docker compose --env-file .env -f infra/docker-compose.yml up -d agent`). It is for personal use and shares your plan's limits. The CLI gets Nano's tools only: no shell, files, web or browser.

The `api` container does not receive `.env` (`OPENAI_API_KEY` / `PAXA_API_KEY` stay isolated to `agent`).

### Voice: Paxa or Wayu

Settings → **Voice** picks the TTS engine. Paxa (the default) is a paid cloud voice. Wayu runs on your GPU (`services/wayu-tts/README.md`); its weights are for non-commercial use only.

Wayu takes about 1.7 GB of RAM, so it is off by default. Start it before choosing it, and stop it when you go back to Paxa:

```bash
docker compose --env-file .env -f infra/docker-compose.yml up -d wayu-tts
docker compose --env-file .env -f infra/docker-compose.yml stop wayu-tts
```

Settings → **Persona** → **Particle** picks ครับ or ค่ะ. It changes how Nano refers to itself and ends sentences, not the voice, so match it to the voice you chose.

### PC control (optional)

Nano can open apps, control music and volume, and type dictated text on this Windows PC, with its own cursor. With a Claude sign-in it can also do several steps inside one app, such as finding a song and playing it, or drafting a chat message that you send yourself. It asks the first time it uses an app and remembers your answer in `data/pc-apps.json`; delete the app there to be asked again. Pictures of that app's window are sent to Claude while it works. It needs `NANO_PC_TOKEN` in `.env` and a small Windows program running outside Docker (the desktop app starts it): see `services/pc-control/README.md`. Press Esc twice to stop Nano.

### First-time Google consent

Open the Connections screen (once the web app is running) or query the API directly:

```bash
curl -s "http://127.0.0.1:8080/connections/google?refresh=true"
```

If `connected` is `false` and `consent_url` is set, open `consent_url` in a browser and approve access once. Credentials persist in the `google-creds` Docker volume. Set the GCP OAuth consent screen to **In production** so refresh tokens do not expire after 7 days.

### Ports and security

All published ports are bound to `127.0.0.1` only:

- `127.0.0.1:7880`, `7881`, `7882/udp` — LiveKit server
- `127.0.0.1:8000` — ASR (Typhoon and PoopeyASR)
- `127.0.0.1:8001` — `workspace-mcp`
- `127.0.0.1:8002` — Wayu TTS, when started
- `127.0.0.1:8080` — `nano-api`
- `127.0.0.1:5173` — web UI (nginx)

### Web UI

The compose `web` service serves the built UI at http://localhost:5173 (open that exact address, not 127.0.0.1: the api CORS `WEB_ORIGIN` defaults to `http://localhost:5173`; hold the button or Ctrl+Space to talk). For development, run `pnpm --dir web dev` (also port 5173, so stop the compose `web` service first) against the compose `api`. Checks: `pnpm --dir web test`, `typecheck`, `build`, and `pnpm --dir web e2e` (Playwright smoke test with a fake mic; needs the running stack; run `pnpm --dir web exec playwright install chromium` once).

### LiveKit notes

- The System panel's CPU and RAM come from a small Windows process; the desktop app starts it, and `services/host-stats/README.md` shows how to do it by hand.
- `agent` shares `livekit`'s network namespace. If `livekit` is recreated, restart `agent` too (`docker compose restart agent`).
- `livekit` runs with `--dev`, so `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` must stay `devkey` / `secret`.

### Logs and lifecycle

```bash
# Tail logs for all or specific services
docker compose --env-file .env -f infra/docker-compose.yml logs -f agent api

# Check aggregated health
curl -s http://127.0.0.1:8080/health

# Stop the stack (keeps volumes and ./data)
docker compose --env-file .env -f infra/docker-compose.yml down
```

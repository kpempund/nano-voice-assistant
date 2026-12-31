# Nano (นาโน)

Thai push-to-talk voice assistant built on LiveKit Agents, Typhoon or Paxa PoopeyASR, OpenAI Responses or Claude Code, Paxa or local Wayu TTS, and `workspace-mcp`.

Nano runs on Windows as an ordinary app. It has its own window and tray icon, and listens for Ctrl+Space in any app.

## Run

You need Windows 11, [uv](https://docs.astral.sh/uv/), [Rust](https://rustup.rs) with the Visual Studio C++ build tools, Node with pnpm, and a filled-in [`.env`](#required-env-keys). The speech models are converted from the ones in Docker, so Docker is needed once ([`services/asr-rs`](services/asr-rs/README.md)).

Once:

```powershell
infra\setup-native.ps1            # LiveKit, Python packages, speech recognition
infra\import-google-login.ps1     # only if you ran Nano in Docker before: keeps its Google login
pnpm --dir web install
pnpm --dir desktop install
```

`setup-native.ps1 -LocalVoice` also installs [the Wayu voice](#voice-paxa-or-wayu) (5.5 GB). Running it again is safe.

Then build and install the app:

```powershell
pnpm --dir desktop tauri build
desktop\src-tauri\target\release\bundle\nsis\Nano_0.1.0_x64-setup.exe
```

It installs for you only, without administrator rights. The installer holds the app, not the services: keep the checkout. For development, `pnpm --dir desktop tauri dev`.

What it does:

- It starts LiveKit, speech recognition, `workspace-mcp`, the agent, the API, `pc-control` and `host-stats` itself, hidden. It restarts them if they stop, and ends them when you choose **Quit** in the tray. Closing the window leaves Nano in the tray.
- A port that already answers is used as it is. If Nano's containers are running, it asks once whether to stop them; it never starts Docker.
- Windows may ask whether `livekit-server.exe` may use the network. Either answer works: Nano only needs the sound to reach this PC.
- The services come from the checkout it was built from, or from `NANO_HOME`. `.env`, `secrets/` and `data/` are read there too, unless `NANO_DATA_HOME` names another checkout; set it when you build to make it the default.
- Logs are in `data/logs/`. The tray tooltip names a service that is not running (Nano gave up on it, or it has not answered on its port for 60 s), or a port that another program uses.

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

Settings → **Speech recognition** picks the recognizer. Both run on the CPU. PoopeyASR (by Paxa Labs, CC BY-SA 4.0) also takes boost words, such as names. Its
weights are gated: see `services/asr/README.md` for the one-time download. Only the chosen one is
kept in memory, so the first turn after a switch waits for it to load (under a second; several in Docker, where the
ASR status shows it as warming).

### AI model: OpenAI or Claude Code

Settings → **AI model** picks the provider and model. OpenAI (the default) uses `OPENAI_API_KEY`.

Claude Code runs the official Claude Code CLI beside the agent, on your own Claude plan. Sign in once: run `claude setup-token`, put the result in `.env` as `CLAUDE_CODE_OAUTH_TOKEN`, then quit and open Nano. It is for personal use and shares your plan's limits. With it Nano can also find and read files on this PC (not passwords, keys or `.env`) and use the web. Commands and file changes work with either model, on Windows only, and each one waits for your yes; there is no undo.

Only the agent receives `OPENAI_API_KEY` and `CLAUDE_CODE_OAUTH_TOKEN`; `PAXA_API_KEY` goes to the agent and the API (for **Listen**).

### Voice: Paxa or Wayu

Settings → **Voice** picks the TTS engine. Paxa (the default) is a paid cloud voice. Wayu runs on your NVIDIA GPU (`services/wayu-tts/README.md`); its weights are for non-commercial use only.

Nano starts Wayu when you choose it and stops it when you go back to Paxa. It takes 15 to 30 s to load, about 2 GB of RAM and 0.7 GB of GPU memory, and Nano then opens that much more slowly.

Settings → **Persona** → **Particle** picks ครับ or ค่ะ. It changes how Nano refers to itself and ends sentences, not the voice, so match it to the voice you chose.

### PC control (optional)

Nano can open apps, control music and volume, and type dictated text on this Windows PC, with its own cursor. With a Claude sign-in it can also do several steps inside one app, such as finding a song and playing it, or drafting a chat message that you send yourself. It asks the first time it uses an app and remembers your answer in `data/pc-apps.json`; delete the app there to be asked again. Pictures of that app's window are sent to Claude while it works. It needs `NANO_PC_TOKEN` in `.env` and a small Windows program that the app starts: see `services/pc-control/README.md`. Press Esc twice to stop Nano.

### First-time Google consent

Open the **Connections** page. If Google is not connected, open the link there in a browser and approve access once. The login is kept in `data/google/`. Set the GCP OAuth consent screen to **In production** so refresh tokens do not expire after 7 days.

### Ports and security

Everything listens on `127.0.0.1` only, except the sound port of LiveKit:

- `7880`, `7882/udp` — LiveKit. The sound port is also open on this PC's own network addresses, because Windows cannot send WebRTC sound from there to `127.0.0.1`. Sound is encrypted, and joining needs a token from `127.0.0.1`.
- `8000` — speech recognition
- `8001` — `workspace-mcp`
- `8002` — Wayu, when chosen
- `8080` — `nano-api`
- `8081` — the agent's health page
- `8090` — `host-stats`, `8091` — `pc-control`

## Alternative: Docker compose

The same services in containers, with the page in a browser. `pc-control` and `host-stats` still run on Windows: see their READMEs. Do not run it beside the app: they use the same ports.

```bash
docker compose --env-file .env -f infra/docker-compose.yml up -d --build
```

- The desktop app can use these containers too (answer **No** when it asks), once they are built with `--build` from this version: older ones refuse the app's page.
- Wayu is started and stopped by hand: `docker compose --env-file .env -f infra/docker-compose.yml up -d wayu-tts` (and `stop wayu-tts`).
- The Google login is in the `google-creds` volume. After a change to `.env`, run `up -d` again for the service.
- `agent` shares `livekit`'s network namespace. If `livekit` is recreated, restart `agent` too.
- `livekit` runs with `--dev`, so `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` must stay `devkey` / `secret`.

### Web UI

The compose `web` service serves the built UI at http://localhost:5173 (open that exact address, not 127.0.0.1: the api CORS `WEB_ORIGIN` defaults to `http://localhost:5173`; hold the button or Ctrl+Space to talk). For development, run `pnpm --dir web dev` (also port 5173, so stop the compose `web` service first) against the compose `api`. Checks: `pnpm --dir web test`, `typecheck`, `build`, and `pnpm --dir web e2e` (Playwright smoke test with a fake mic; needs the running stack; run `pnpm --dir web exec playwright install chromium` once).

### Logs and lifecycle

```bash
# Tail logs for all or specific services
docker compose --env-file .env -f infra/docker-compose.yml logs -f agent api

# Check aggregated health
curl -s http://127.0.0.1:8080/health

# Stop the stack (keeps volumes and ./data)
docker compose --env-file .env -f infra/docker-compose.yml down
```

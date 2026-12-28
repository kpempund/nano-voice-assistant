# pc-control

The Windows side of Nano's PC control: opens and switches apps, controls music and volume, types
dictated text, and draws Nano's own cursor. It is a program of its own, and the agent has no other way to touch Windows, so
it calls this program. It works only on the apps in `apps.yaml`, runs as you, and listens on this
machine only (`127.0.0.1:8091`).

## Set up once

1. Put a token in `.env` at the repo root as `NANO_PC_TOKEN=`. This prints one:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

2. Install, from the repo root:

   ```powershell
   uv sync --project services/pc-control
   ```

3. Rebuild the agent and the web page, so they have this feature and the token:

   ```powershell
   docker compose --env-file .env -f infra/docker-compose.yml up -d --build agent web
   ```

## Start and stop

The desktop app starts it when `NANO_PC_TOKEN` is set, and stops it on Quit; its output goes to
`data/logs/pc-control.log`. Apps that it opened stay open.

`data/logs/pc-control.log` has only what the program printed, such as a crash at start;
`data/pc-control.log` is its own record of what it did.

To use Nano in the browser only, start it in the background (PowerShell, repo root):

```powershell
Start-Process "services\pc-control\.venv\Scripts\pythonw.exe" -ArgumentList "-m pc_control"
```

Connections on the Nano page shows "PC control" online within 15 seconds. The log is
`data/pc-control.log`. Stop it by ending the `pythonw` process that runs `-m pc_control`; Nano then
says PC control is off and everything else keeps working.

To start it at every sign-in, put a shortcut to that `pythonw.exe` with `-m pc_control` in the
Startup folder (`Win+R`, `shell:startup`). Delete the shortcut to undo it.

Do not run it as administrator.

## Using it

- **Press Esc twice within a second** to stop Nano: a task, typing, or waiting for an app to open.
  It works in every app.
- Nano never sends a chat message. It writes a draft and you send it. Enter is pressed only for a search.
- During a task the app comes to the front once. Then you can go back to your own window; Nano works
  behind it where the app allows that.
- Terminals, password managers and windows opened as administrator are always refused.
- Allowed apps are in `data/pc-apps.json`. Delete an entry and restart this program to be asked again.
- Typing goes where the app's text cursor already is. It stops if another window comes to the front.
- **Open Spotify through Nano if you want to type in it.** Spotify hides its text fields unless it
  is started with a switch that Nano adds. If Spotify is already open, quit it first. Music and
  volume work either way.

## Thai names for an app

Every installed app works by its Windows name. An entry in `apps.yaml` adds Thai spellings and hints
(the top of the file explains them). Restart this program after a change.

## Tests

```powershell
uv run --project services/pc-control pytest services/pc-control -q              # safe any time
uv run --project services/pc-control pytest services/pc-control -q -m desktop   # opens a test window; hands off the keyboard
```

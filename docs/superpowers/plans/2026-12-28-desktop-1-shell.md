# Desktop 1: Shell, Hotkey and Popup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nano runs as a Windows app: hold Ctrl+Space in any program, talk, and see a small popup, with the backend still in Docker.

**Architecture:** A Tauri 2 app in `desktop/` loads the existing `web/` build. The hidden main window keeps the one LiveKit session. Rust owns the hotkey, the popup window, the tray and the child processes, and talks to the page through Tauri events.

**Tech Stack:** Tauri 2.13, Rust ≥ 1.94, React 19, Vitest, `windows` and `win32job` crates.

**Spec:** [2026-12-28-desktop-app-design.md](../specs/2026-12-28-desktop-app-design.md) (§3–7), mockup `../specs/2026-12-28-nano-popup-mockup.html`

## Global Constraints

- Windows 11 x64 only. UI text in English, Nano's speech in Thai.
- The browser version must keep working: every desktop behaviour is behind `isDesktop()`.
- Services listen on `127.0.0.1` only. Never log `.env` values or transcripts.
- Popup: 400 px wide, 16 px above the work area, never takes focus.
- Both windows use the same browser arguments (WebView2 requires it when they share a data folder): `--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection --autoplay-policy=no-user-gesture-required --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows`
- The app finds the services in the checkout it was built from (`NANO_HOME` overrides). `.env`, `secrets/` and `data/` are there too, unless `NANO_DATA_HOME` is set at run time or was set at build time.
- Checks: `pnpm --dir web test`, `pnpm --dir web typecheck`, `cargo test --manifest-path desktop/src-tauri/Cargo.toml`.

## Review Focus

1. Ctrl released before Space (or the reverse): the turn ends once, and the next press works. → Task 3
2. The popup appears while you type in another app: no keystroke is lost and focus stays. → Task 5
3. An email longer than the card: all of it can be read before Approve. → Task 5
4. The PC wakes from sleep, then a press: "Nano is starting…", and it connects by itself. → Task 6
5. pc-control or the containers already run from before: nothing starts twice. → Task 7

## File map

| File | Responsibility |
|---|---|
| `desktop/package.json` | Tauri CLI, scripts `dev`, `build` |
| `desktop/src-tauri/tauri.conf.json`, `capabilities/default.json` | windows, CSP, permissions |
| `desktop/src-tauri/src/lib.rs` | wiring: plugins, commands, windows |
| `…/home.rs` | where the repository is |
| `…/hotkey.rs` | combo parsing, registration, hold watching |
| `…/popup.rs` | popup position, size, click-through |
| `…/tray.rs` | tray menu, close to tray |
| `…/supervisor.rs`, `…/services.rs` | process control; the list of services |
| `web/src/desktop/tauri.ts` | the only file that imports `@tauri-apps/api` |
| `web/src/desktop/DesktopBridge.tsx` | Tauri events ↔ the Nano session |
| `web/src/desktop/popupView.ts` | pure: session state → `PopupView` |
| `web/src/session/useNanoStatus.ts` | mood and label, moved out of `MainPage` |
| `web/popup.html`, `web/src/popup/{main.tsx,Popup.tsx,popup.css}` | the popup page |

---

### Task 1: Nano's page in a Tauri window

**Files:**
- Create: `desktop/package.json`, `desktop/src-tauri/{Cargo.toml,build.rs,tauri.conf.json,capabilities/default.json}`, `desktop/src-tauri/src/{main.rs,lib.rs}`, `desktop/src-tauri/icons/`
- Create: `web/src/desktop/tauri.ts`
- Modify: `api/nano_api/app.py:34-40`, `.gitignore` (`desktop/node_modules/`, `desktop/src-tauri/target/`, `desktop/src-tauri/gen/`)
- Test: `api/tests/test_app.py`

**Interfaces:**
- Produces: `nano_desktop::run()`; window labels `main` and (Task 5) `popup`; const `BROWSER_ARGS`.
- Produces (`tauri.ts`): `isDesktop(): boolean` (`"__TAURI_INTERNALS__" in window`), `call<T>(cmd: string, args?: Record<string, unknown>): Promise<T>`, `listen<T>(event: string, fn: (payload: T) => void): () => void`, `emitTo(label: "main" | "popup", event: string, payload: unknown): void`.

- [ ] **Step 1: Write the failing test** in `api/tests/test_app.py`

```python
def test_cors_allows_the_desktop_app(client):
    r = client.options("/healthz", headers={
        "Origin": "http://tauri.localhost", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://tauri.localhost"
```

- [ ] **Step 2:** Run `uv run --project api pytest api/tests/test_app.py -q`. Expected: 1 failed.
- [ ] **Step 3:** In `app.py` add `DESKTOP_ORIGIN = "http://tauri.localhost"` and allow `[resolved.web_origin, DESKTOP_ORIGIN]`. It is not a setting, because `.env` files already set `WEB_ORIGIN`.
- [ ] **Step 4:** Run the same command. Expected: all pass.
- [ ] **Step 5: Create the Tauri project.** `identifier` `app.nano.desktop`, `productName` `Nano`, `frontendDist` `../../web/dist`, `devUrl` `http://localhost:5173`, `beforeDevCommand` `pnpm --dir ../web dev`, `beforeBuildCommand` `pnpm --dir ../web build`, `windows: []` (created in code). CSP: `default-src 'self'; connect-src ipc: http://ipc.localhost http://localhost:8080 http://localhost:7880 ws://localhost:7880; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob: mediastream:; font-src 'self' data:`. Capability `core:default` for `main` and `popup`. Icons: `pnpm --dir desktop tauri icon ../web/public/favicon.svg`.
- [ ] **Step 6: Build the main window in `lib.rs`**: `WebviewWindowBuilder` label `main`, 1280×800, minimum 420×600, `additional_browser_args(BROWSER_ARGS)`, `on_permission_request` returning `Allow` for the microphone kind and `Default` for the rest, `on_navigation` allowing only the app's own origin (and `devUrl` in debug). Links such as the Google consent page must open in the default browser: add `tauri-plugin-opener` and handle `on_new_window` with it.
- [ ] **Step 7: Check by hand.** Run `docker compose --env-file .env -f infra/docker-compose.yml up -d --build api`, stop the compose `web` service, then `pnpm --dir desktop tauri dev`. Expected: the main screen connects, holding the button works with sound, no microphone prompt, "Connect Google" opens the default browser.
- [ ] **Step 8: Commit** `feat(desktop): Nano's page in a Tauri window`

### Task 2: Tray, single instance, start with Windows

**Files:**
- Create: `desktop/src-tauri/src/tray.rs`
- Modify: `desktop/src-tauri/src/lib.rs`, `Cargo.toml` (`tauri-plugin-single-instance`, `tauri-plugin-autostart`)

**Interfaces:**
- Consumes: window `main`.
- Produces: `tray::build(app: &AppHandle) -> tauri::Result<()>`, `tray::set_status(app: &AppHandle, text: &str)` (tooltip), `show_main(app: &AppHandle)`, `start_hidden(args: &[String]) -> bool`.

- [ ] **Step 1: Failing tests** in `lib.rs`

```rust
#[test] fn starts_hidden_only_with_the_flag() {
    assert!(start_hidden(&["nano.exe".into(), "--hidden".into()]));
    assert!(!start_hidden(&["nano.exe".into()]));
}
```

- [ ] **Step 2:** Run `cargo test --manifest-path desktop/src-tauri/Cargo.toml`. Expected: does not compile, `start_hidden` missing.
- [ ] **Step 3:** Implement. Menu: "Open Nano", "Start with Windows" (checked from the autostart plugin, registered with `["--hidden"]`), "Quit". Left click opens Nano. Closing `main` prevents the close and hides it. A second launch calls `show_main`.
- [ ] **Step 4:** Run the tests. Expected: pass. By hand: close hides to the tray, a second launch brings the window back, Quit ends the process.
- [ ] **Step 5: Commit** `feat(desktop): tray, single instance, start with Windows`

### Task 3: Ctrl+Space from any app

**Files:**
- Create: `desktop/src-tauri/src/hotkey.rs`
- Modify: `desktop/src-tauri/src/lib.rs`, `Cargo.toml` (`tauri-plugin-global-shortcut`, `windows` with `Win32_UI_Input_KeyboardAndMouse`)

**Interfaces:**
- Produces: command `set_hotkey(combo: String) -> Result<(), String>`; event `ptt` to `main` with payload `"press" | "release" | "cancel"`.
- Produces: `struct Combo { ctrl, alt, shift, meta: bool, vk: u16 }`, `Combo::parse(&str) -> Option<Combo>` accepting exactly what `web/src/ptt/keys.ts` `parseCombo` accepts; `struct Keys { main: bool, mods: bool, esc: bool }`; `fn after_press(k: Keys) -> Option<Ptt>`; `enum Ptt { Press, Release, Cancel }`.

- [ ] **Step 1: Failing tests** in `hotkey.rs`

```rust
#[test] fn parses_what_settings_can_store() {
    assert_eq!(Combo::parse("Ctrl+Space").unwrap().vk, 0x20);
    assert_eq!(Combo::parse("Alt+KeyA").unwrap().vk, 0x41);
    assert_eq!(Combo::parse("F9").unwrap().vk, 0x78);
    assert!(Combo::parse("Meta+Numpad1").unwrap().meta);
    for bad in ["", "Ctrl", "Ctrl+", "Space+KeyA", "Ctrl+Nope"] { assert!(Combo::parse(bad).is_none(), "{bad}"); }
}
#[test] fn a_hold_ends_when_any_key_of_it_is_up() {
    let k = |main, mods, esc| after_press(Keys { main, mods, esc });
    assert_eq!(k(true, true, false), None);
    assert_eq!(k(false, true, false), Some(Ptt::Release));
    assert_eq!(k(true, false, false), Some(Ptt::Release));
    assert_eq!(k(true, true, true), Some(Ptt::Cancel));
}
```

- [ ] **Step 2:** Run the Rust tests. Expected: do not compile.
- [ ] **Step 3:** Implement. On the plugin's `Pressed`, emit `press` and start one thread that reads `GetAsyncKeyState` every 10 ms, feeds `after_press`, emits its result and ends. The plugin's own `Released` watches only the main key, so ignore it. A press while a thread is alive is ignored. `set_hotkey` registers the new key before dropping the old one. On failure the old one stays, and the error is `"<combo> is already used by another program"`.
- [ ] **Step 4:** Run the tests. Expected: pass.
- [ ] **Step 5: Check by hand** with a temporary log line: in Notepad and in VS Code, release Ctrl first, then Space first, 10 times each. Expected: 20 presses, 20 releases, no autocomplete in VS Code.
- [ ] **Step 6: Commit** `feat(desktop): system-wide push-to-talk key`

### Task 4: The session follows the system-wide key

**Files:**
- Create: `web/src/desktop/DesktopBridge.tsx`, `web/src/components/PttKeyboard.tsx`, `web/src/session/useNanoStatus.ts`
- Modify: `web/src/App.tsx`, `web/src/pages/MainPage.tsx`, `web/src/pages/SettingsPage.tsx`, `web/package.json` (`@tauri-apps/api`)
- Test: `web/src/desktop/DesktopBridge.test.tsx`, `web/src/pages/MainPage.test.tsx`, `web/src/pages/SettingsPage.test.tsx`

**Interfaces:**
- Consumes: `tauri.ts` (Task 1); `set_hotkey` and event `ptt` (Task 3); `useNano()`.
- Produces: `useNanoStatus(): { ready: boolean; gone: boolean; held: boolean; mood: OrbMood; label: string }`, the logic now in `MainPage` moved unchanged; `<DesktopBridge />`, mounted once inside `NanoSessionRoot`, on every page.
- Produces: `<PttKeyboard controller combo enabled />`, a component around `usePttKeyboard`, rendered only when `!isDesktop()`.

- [ ] **Step 1: Failing tests.** Mock `@/desktop/tauri` with a fake event bus.
  - `ptt "press"` → `controller.press()` called once; `"release"` → `release()`; `"cancel"` → `cancel()`.
  - A window `blur` while held → `release()` **not** called.
  - Settings load with `ptt_key: "Alt+KeyN"` → `call("set_hotkey", { combo: "Alt+KeyN" })`.
  - Settings, Save with a changed `ptt_key`: `set_hotkey` is called before `PUT /settings`. It rejects → the page shows the message, the draft stays, and `PUT /settings` is not sent. The PUT fails after `set_hotkey` worked → `set_hotkey` is called again with the saved key.
  - `isDesktop()` false → no `listen`, no `call`, and Ctrl+Space in the page still presses (the existing tests).
- [ ] **Step 2:** Run `pnpm --dir web test src/desktop src/pages`. Expected: the new ones fail.
- [ ] **Step 3:** Implement. Settings shows under the key on the desktop only: `Works in every app. While Nano runs, other apps do not receive this key.`
- [ ] **Step 4:** Run `pnpm --dir web test` and `pnpm --dir web typecheck`. Expected: pass.
- [ ] **Step 5: Check by hand:** with Nano hidden in the tray, hold Ctrl+Space in Notepad and ask the time. Expected: a spoken answer. Repeat after 10 min hidden.
- [ ] **Step 6: Commit** `feat(desktop): talk to Nano from any app`

### Task 5: The popup

**Files:**
- Create: `web/popup.html`, `web/src/popup/{main.tsx,Popup.tsx,popup.css}`, `web/src/desktop/popupView.ts`, `desktop/src-tauri/src/popup.rs`
- Modify: `web/vite.config.ts` (second input `popup.html`), `web/src/desktop/DesktopBridge.tsx`, `web/src/components/Orb.tsx` (optional `level?: number` prop used instead of the track), `desktop/src-tauri/src/lib.rs`
- Test: `web/src/desktop/popupView.test.ts`, `web/src/popup/Popup.test.tsx`, `desktop/src-tauri/src/popup.rs`

**Interfaces:**
- Consumes: `useNanoStatus`, `ConfirmCard`, `TaskRecord`, `ConfirmRecord`, `activeConfirmId`, `activeTaskId`.
- Produces:

```ts
export type PopupView =
  | { kind: "hidden" }
  | { kind: "listen" }
  | { kind: "think"; label: string }
  | { kind: "speak"; text: string }
  | { kind: "confirm"; record: ConfirmRecord; listening: boolean }
  | { kind: "task"; task: TaskRecord }
  | { kind: "notice"; tone: "info" | "error"; text: string }
export interface PopupInput {
  mainFocused: boolean; held: boolean; mood: OrbMood; label: string
  reply: string | null            // Nano's text since your last message; null 2.5 s after the voice ends
  confirm: ConfirmRecord | null; task: TaskRecord | null
  notice: { tone: "info" | "error"; text: string } | null
}
export function popupView(s: PopupInput): PopupView
```

- Produces: events `popup-view` (`PopupView`) and `popup-level` (number 0–1, 30 per second, only in `listen`, `speak` or a listening `confirm`) to `popup`; event `popup-action` to `main`: `{ type: "approve" | "cancel"; id: string } | { type: "stop"; id: string }`.
- Produces: commands `popup_layout(height: f64, interactive: bool)`, `popup_hide()`; `fn popup_rect(work: Rect, scale: f64, height: f64) -> Rect` in physical pixels.

- [ ] **Step 1: Failing tests.**

`popupView.test.ts`, starting from an idle `base` input:

```ts
expect(popupView(base)).toEqual({ kind: "hidden" })
expect(popupView({ ...base, held: true })).toEqual({ kind: "listen" })
expect(popupView({ ...base, held: true, mainFocused: true })).toEqual({ kind: "hidden" })
expect(popupView({ ...base, mood: "think", label: "Checking your calendar…" })).toEqual({ kind: "think", label: "Checking your calendar…" })
expect(popupView({ ...base, mood: "speak", label: "Speaking" })).toEqual({ kind: "think", label: "Speaking" }) // the voice starts before its text
expect(popupView({ ...base, reply: "ได้ครับ", task })).toEqual({ kind: "speak", text: "ได้ครับ" })
expect(popupView({ ...base, mood: "think", label: "Thinking", task })).toEqual({ kind: "task", task })
expect(popupView({ ...base, held: true, confirm })).toEqual({ kind: "confirm", record: confirm, listening: true })
expect(popupView({ ...base, held: true, notice })).toEqual({ kind: "notice", ...notice })
```

`Popup.test.tsx`: a `confirm` view for an email with a 3,000-character body has the whole body in the document inside a scrolling element; Approve emits `popup-action` with that record's id; `listen` has no buttons; layout is called with `interactive` true only for `confirm` and `task`.

`popup.rs`:

```rust
#[test] fn sits_above_the_taskbar_in_the_middle() {
    let work = Rect { x: 1920, y: 0, w: 1920, h: 1032 };
    assert_eq!(popup_rect(work, 1.0, 52.0), Rect { x: 1920 + 760, y: 1032 - 16 - 52, w: 400, h: 52 });
    assert_eq!(popup_rect(work, 1.5, 52.0), Rect { x: 1920 + 660, y: 1032 - 24 - 78, w: 600, h: 78 });
}
```

- [ ] **Step 2:** Run both suites. Expected: fail.
- [ ] **Step 3: Rust side.** Window `popup`: URL `popup.html`, transparent, no decorations, no shadow, always on top, not in the taskbar, `focusable(false)`, `focused(false)`, hidden, `content_protected(true)`, `BROWSER_ARGS`. `popup_layout` picks the monitor under the mouse when the popup goes from hidden to shown and keeps it until hidden, places it with `popup_rect`, calls `set_ignore_cursor_events(!interactive)`, and shows it without activating it.
- [ ] **Step 4: Page side.** Styles come from the mockup, on top of `hud.css`. `Popup` measures itself with `ResizeObserver` and calls `popup_layout`. `confirm` renders the existing `ConfirmCard` with `active`; its `onDecision` emits `popup-action` and resolves `"ok"`. The bridge ignores an action whose id is not the active one, and shows RPC failures as an error notice. Fade 120 ms in, 200 ms out, none with reduced motion.
- [ ] **Step 5:** Run both suites and the typecheck. Expected: pass.
- [ ] **Step 6: Check by hand,** and write the results in `docs/spikes/S9-desktop.md`: (a) type in Notepad while Nano answers: no letters lost; (b) approve and cancel an email **draft** by mouse, then by voice; (c) second monitor; (d) a full-screen video; (e) a pc-control typing request into Notepad completes while the popup shows; (f) `pc_task` still sees the app, not the popup.
- [ ] **Step 7: Commit** `feat(desktop): popup`

### Task 6: Stay ready

**Files:**
- Create: `web/src/desktop/reconnect.ts`
- Modify: `web/src/session/NanoSessionProvider.tsx` (the "Idle disconnect" effect), `web/src/desktop/DesktopBridge.tsx`
- Test: `web/src/desktop/reconnect.test.ts`, `web/src/session/NanoSessionProvider.test.tsx`

**Interfaces:**
- Produces: `reconnectDelay(attempt: number): number`, in ms.

- [ ] **Step 1: Failing tests.**
  - `[0,1,2,3,9].map(reconnectDelay)` equals `[2000, 5000, 15000, 30000, 30000]`.
  - Desktop, 10 min after a turn: the `new_session` RPC is sent once, the session is not ended. Another 10 min with no turn: nothing is sent.
  - Desktop, 10 min with no turn at all: nothing is sent. Browser: ends the session as before.
  - Desktop, status `disconnected`: `reconnect` after 2 s. Failure `mic-blocked`: never by itself.
  - `ptt "press"` while not ready: the popup gets `{ kind: "notice", tone: "info", text: "Nano is starting…" }`, `reconnect` is called if the session is gone, and `controller.press` is not called.
- [ ] **Step 2:** Run `pnpm --dir web test src/desktop src/session`. Expected: the new ones fail.
- [ ] **Step 3:** Implement. A "turn" is a push-to-talk press that was not cancelled. The attempt counter resets once connected.
- [ ] **Step 4:** Run all web tests. Expected: pass. By hand: sleep the PC for 5 min, wake it, wait 30 s, press. Expected: it answers.
- [ ] **Step 5: Commit** `feat(desktop): stay connected`

### Task 7: Start and watch the services

**Files:**
- Create: `desktop/src-tauri/src/{home.rs,supervisor.rs,services.rs}`
- Modify: `desktop/src-tauri/src/lib.rs`, `Cargo.toml` (`win32job = "2"`), `README.md`, `services/pc-control/README.md`, `services/host-stats/README.md`, `docs/design.md` (D18, §4, §10, §12, §16)

**Interfaces:**
- Produces: `struct Home { pub code: PathBuf, pub data: PathBuf }` and `Home::find() -> Result<Home, String>`: `code` is `NANO_HOME`, else the checkout from `CARGO_MANIFEST_DIR`; `data` (the folder that has `.env`, `secrets/`, `data/`) is `NANO_DATA_HOME` from the environment, else from `option_env!` at build time, else `code`. An error dialog if `code` has no `infra/docker-compose.yml`.
- Produces:

```rust
pub struct Service { pub name: &'static str, pub program: PathBuf, pub args: Vec<String>, pub cwd: PathBuf,
                     pub env: Vec<(String, String)>, pub port: u16, pub needs: Vec<u16> }
pub enum Status { Waiting, Running, External, Failed }
pub struct Supervisor;
impl Supervisor {
    pub fn start(services: Vec<Service>, logs: PathBuf, on_change: impl Fn(&str, &Status) + Send + 'static) -> Self;
    pub fn want(&self, name: &str, on: bool); // start or stop one service while running; all are wanted at start
    pub fn stop(self);
}
pub struct Restarts; // new() and next(&mut self, now: Instant) -> Option<Duration>
pub fn services(home: &Home) -> Vec<Service>;
```

- [ ] **Step 1: Failing tests.**
  - `Restarts`: four exits in a row give 1, 2, 5, 10 s; the fifth within 10 min gives `None`; an exit more than 10 min after the first starts again at 1 s.
  - A port bound by the test → `External`, and the program is not started.
  - A `needs` port that opens after 300 ms → the service starts only then.
  - `want(name, false)` ends that child and does not restart it; `want(name, true)` starts it again.
  - A test child (`cmd /c ping -n 60 127.0.0.1`) is gone within 2 s of `stop()`, and after its parent process is killed.
  - The child's output is in `logs/<name>.log`.
- [ ] **Step 2:** Run the Rust tests. Expected: do not compile.
- [ ] **Step 3:** Implement. Children get `CREATE_NO_WINDOW` and join a job object with kill-on-close. Logs over 1 MB are moved to `<name>.log.1` at start. A `needs` port may take 60 s. Services: `pc-control` (`services/pc-control/.venv/Scripts/pythonw.exe -m pc_control`, 8091; skipped when `NANO_PC_TOKEN` is empty) and `host-stats` (`pythonw services/host-stats/host_stats.py`, 8090, with pc-control's interpreter).
- [ ] **Step 4:** The containers are still started by hand; their ports show as `External`. (Starting Docker from the app was dropped: plans 2–4 follow at once and would delete it.)
- [ ] **Step 5:** Run the tests. Expected: pass. By hand: start Nano with pc-control and host-stats stopped. Expected: both run hidden, and both are gone after Quit and after Nano is killed.
- [ ] **Step 6:** Update the documents: the desktop app is the main way to run Nano, and the browser still works.
- [ ] **Step 7: Commit** `feat(desktop): start and watch Nano's services`

### Task 8: Installed app

**Files:** Modify: `desktop/src-tauri/tauri.conf.json` (bundle target `nsis`, per-user install), `README.md`

- [ ] **Step 1:** Run `pnpm --dir desktop tauri build` (from a worktree, set `NANO_DATA_HOME` to the main checkout). Expected: an installer in `desktop/src-tauri/target/release/bundle/nsis/`.
- [ ] **Step 2:** Install it, start Nano from the Start menu, repeat Task 5 step 6 (a) and (b), and compare 10 turns' `total_ms` with the browser version. Expected: the median is not higher by more than 100 ms.
- [ ] **Step 3: Commit** `build(desktop): installer`

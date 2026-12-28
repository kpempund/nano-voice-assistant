# Nano as a desktop app: design

| | |
|---|---|
| Status | Approved 2026-12-28. Updated 2026-12-29 for PoopeyASR, the voice picker and the Save button, which reached `master` that day |
| Evidence | [S9](../../spikes/S9-desktop.md) · popup mockup: [2026-12-28-nano-popup-mockup.html](2026-12-28-nano-popup-mockup.html) |
| Plans | [1 shell](../plans/2026-12-28-desktop-1-shell.md) · [2 speech recognition](../plans/2026-12-28-desktop-2-asr.md) · [3 no Docker](../plans/2026-12-28-desktop-3-native.md) · [4 Wayu](../plans/2026-12-28-desktop-4-wayu.md) |

## 1. Why

You want to press Ctrl+Space at any time, in any app, and talk to Nano, and you want Nano to feel like a Windows program, not a web page. In the end nothing should need Docker.

**What you decided**
- Tauri shell; go all the way from the shell to Wayu, in this order.
- Ctrl+Space shows a small popup like Wispr Flow's, in Nano's own look.

**Goals**
1. Hold Ctrl+Space in any app, speak, release, hear the answer. The app in front keeps the keyboard focus.
2. One program to open: tray icon, starts with Windows, starts and stops everything Nano needs.
3. No Docker after plan 4. (After plan 3 if you use Paxa.)

**Non-goals**
- Rewriting the agent in Rust. LiveKit Agents exists for Python and Node.js only, and most of the wait is the language model: 1.35 s of 2.2 s in your logs (Sonnet 5.6 medium, Wayu, turns without tools, median of 30).
- An installer for other people's PCs. The app runs its services from this repository's checkout. Sharing it would need bundled Python, hosted model files and a voice whose licence allows it (Wayu is CC-BY-NC-4.0).
- macOS and Linux, wake word, hands-free mode.

**It would be a failure if** a reply got slower or less accurate than today, Nano took focus while you type, or an email could be approved without its text being visible.

## 2. Approaches considered

| Approach | Trade-off | |
|---|---|---|
| **Tauri; keep React and the Python agent; replace services one at a time** | Reuses about 13,000 lines. Two languages stay. Every step can be undone | **Chosen** |
| Electron | Same reuse, but it ships its own Chromium, and the ASR engine and service control are Rust already | |
| Everything in Rust | Would replace LiveKit Agents, the MCP layer, the confirm gate and PC control, for tens of milliseconds | |

## 3. Shape

```
Nano.exe (Tauri, Rust)
 ├─ main window   web/ as today; hidden to the tray, holds the one LiveKit session
 ├─ popup window  web/popup.html; draws what the main window tells it
 ├─ hotkey        Ctrl+Space anywhere → press / release / cancel → main window
 ├─ tray          Open Nano · Start with Windows · Quit
 └─ supervisor    starts, watches and stops the services
      plan 1: pc-control, host-stats (containers still started by hand)
      plan 2: + nano-asr (Rust)            − asr container
      plan 3: + livekit, workspace-mcp, api, agent   − their containers
      plan 4: + wayu-tts (ONNX)            − Docker
```

- **One session.** The popup never connects to LiveKit. The main window computes a `PopupView` and sends it. Clicks in the popup go back to the main window, which makes the same RPC calls as today.
- **Ports and protocols do not change**, so any service can go back to its container.

## 4. Hotkey

- Uses the existing `ptt_key` setting, default `Ctrl+Space`, changed in Settings as today (it applies on Save).
- Nano owns the combination system-wide while it runs: other apps no longer receive it (autocomplete in VS Code, select column in Excel). Settings says so.
- If another program already owns it: keep the previous key, show the reason in Settings, save nothing.
- Releasing any key of the combination ends the turn. Esc while holding cancels it.
- On the desktop the page's own key handler is off, because it ends the turn when the window loses focus.

## 5. Popup

Bottom centre of the monitor the mouse is on, 16 px above the taskbar, 400 px wide, height to fit. Never takes focus. Clicks pass through unless it has buttons. Left out of screen captures, like Nano's cursor. Colours, Chakra Petch, corner brackets and the orb come from the main screen; labels are English (D2).

| View | When | Shows |
|---|---|---|
| listen | key held | orb, 13-bar mic wave, "Listening" |
| think | waiting for the answer | orb, "Thinking" or the running tool's label |
| speak | Nano speaks | orb, the reply so far, last 3 lines; stays 2.5 s after the voice ends |
| confirm | an action waits for approval | the same card as the main window, amber, with the whole message (scrolls); a mic wave under it while you answer by voice |
| task | a PC task runs | app, current step, Stop |
| notice | not ready, or an error | one sentence, 2.5 s |
| hidden | otherwise, or the main window has focus | nothing |

Order when several apply: main window focused → notice → confirm → listen → speak → task → think.

My calls: no permanent idle pill (Wispr Flow has one; it can be added), and nothing in the popup while the main window has focus.

## 6. Session life on the desktop

- Connects at start and stays connected, so a press works at once.
- After 10 min without a turn the browser version disconnects. The desktop version calls `new_session` instead, once, and only if there was a turn since the last reset. Same effect on memory and cost, no reconnect wait.
- A lost connection (sleep, restarted service) reconnects by itself after 2, 5, 15, then every 30 s. Pressing the key while it is not ready shows "Nano is starting…" and retries now.
- WebView2 must not slow the hidden window: background throttling off, autoplay allowed. The microphone is granted to Nano's own page only.

## 7. Supervisor

- Starts each service hidden, logs to `data/logs/<name>.log`, restarts it after 1, 2, 5, 10 s. Five exits within 10 min: stop trying and say so in the tray tooltip.
- All children sit in one Windows job object, so none survives Nano, even if Nano crashes.
- A port already in use means the service is running elsewhere (a container, or by hand): use it, do not start another.
- `NANO_HOME`, or else the checkout the app was built from, is where the services are found. `.env`, `secrets/` and `data/` are found there too, unless `NANO_DATA_HOME` (at run time or build time) names another checkout.
- Wayu needs over 1 GB of memory, so it runs only while it is the saved voice engine, or while Settings shows it before saving (for **Listen**).
- Everything listens on `127.0.0.1` only.

## 8. Speech recognition (plan 2)

A small Rust server, `nano-asr`, on the `typhoon-asr` library, which runs both Typhoon and PoopeyASR with boost words: same weights, same port 8000, same WebSocket events as `services/asr/serve.py`, one model in memory at a time, 8 threads. The agent does not change. **Passes if**, for each model, its text equals the container's on the six fixtures and on your own recordings, and its median time is no longer than the container's.

## 9. Wayu (plan 4)

Same server, port 8002 and 12 voices, but ONNX Runtime with CUDA replaces PyTorch; the Thai text-to-phoneme step stays in Python. **Passes if**, on 30 sentences neither engine has seen, the median is at most 50 ms above the container's, and you hear no difference in five pairs. **If it fails:** the same server on native Windows PyTorch. Larger on disk, still no Docker.

## 10. Left to the builder

Rust module internals, log rotation, tray icon artwork (from `web/public/favicon.svg`), exact animation timing. Reduced motion must be respected.

# S7: Operating Windows apps with a separate cursor

**Status: PASS.** Spotify and the cursor first; the other apps in the live try below. Run 2026-12-27 on Windows 11 (build 26300), three 1920×1080 monitors at 100 % scaling, Python 3.12, `uiautomation` 2.0.29, `winrt-Windows.Media.Control`, Pillow. The scripts were throwaway and are not kept; the parts worth reusing are below.

## Results

| Question | Result | Detail |
|---|---|---|
| Does Spotify show its buttons? | **Only when started with `--force-renderer-accessibility`** | Without it: 140 elements, all window frame. With it: 188 at start, about 2,200 on a search page. Asking the running app to turn accessibility on did nothing. |
| Search and play without the mouse | **pass** (1 of 1) | Set the search box to "Bodyslam", pressed "Play Bodyslam", music started within 0.7 s of the press |
| Play, pause, next through Windows' media session | **pass** (4 of 4 commands) | Each call returned in under 10 ms; state was right 1.2 s later. It works whether or not Spotify was started with the flag. |
| Bring an app forward from a background program | **pass** (10 of 10) | Plain `SetForegroundWindow` worked 1 of 5 times. Attaching to the front window's input thread first worked 5 of 5, then 10 of 10. |
| Start Spotify | **pass**, but it may open behind | Window after 1.2–2.9 s. It did not always come to the front, so bring it forward separately. |
| Press without taking the front | **pass with a guard** | Unguarded, pressing or setting text pulled Spotify to the front. With the guard below: 8 of 8 presses and 8 of 8 text sets left the front window alone. |
| Raise an app without giving it the keyboard | **pass** (1 of 1) | `SetWindowPos` topmost, then not topmost, with `SWP_NOACTIVATE` |
| Type Thai with simulated keys | 13 of 13 intact, **20 not reached** | Into Spotify's search box. Both runs (4, then 9 phrases) stopped by themselves because another window came to the front. What came forward was not recorded. |
| Cursor window | **pass** on one monitor | Median 6.9 ms a frame, worst 8.1 ms. Clicks pass through. 0 of its pixels in a screen capture, 125 with the exclusion off. |
| Thai text in the cursor label | **pass** | Pillow with `LeelawUI.ttf` places vowels and tone marks correctly |
| Capture of an app behind another window | works for Spotify when started with the flag | Without the flag the image was blank |

**Not tested in the spike:** any app except Spotify; monitors with different scaling; which Claude model suits the worker.

## Settled since, with `services/pc-control`

Its desktop tests use a small test window, not your apps.

| Question left open | Result |
|---|---|
| Does the cursor window take focus? | No. The front window stayed the same on all three monitors, the cursor was in the right place, clicks passed through and captures did not show it. |
| 20 Thai phrases in a row | 20 of 20 intact, plus one long text. 1,000 characters take about 4 s. |
| Password field, or a button in focus | Refused; nothing typed |
| Windows media sessions in a single-threaded COM apartment | Fails with 0x8001010e. The program runs COM multithreaded. |

## Live try, 2026-12-27

Synthetic Thai speech (Wayu) through the real path: LiveKit, speech recognition, Claude Code, then this PC. Sonnet 5.6 `medium` unless noted.

| Check | Result |
|---|---|
| "หยุดเพลง", key release to music stopped | Haiku 5.5 `low`: median 1.1 s, worst 1.5 s (10 runs). Sonnet: median 1.5 s, worst 2.0 s (10 runs) |
| Open 8 apps by voice | 7 of 8. "เอดจ์" was misheard in all 4 tries and Nano asked instead; Edge opens by direct command. Cursor took over two minutes to start the first time that week, so it was first reported as not open; the second try worked |
| Dictation | What Nano heard arrived intact: VS Code 5, Cursor 3, Discord 4, LINE 3, Spotify's search 2. When the app's name was misheard, Nano asked and typed nothing |
| Discord and LINE | Drafts only, deleted afterwards. Nothing was sent |
| Volume | Set and unmute worked. "เบาเสียงหน่อย" and "ปิดเสียง" were misheard; Nano asked |
| Esc twice during a long text | Stopped at 540 characters |
| "หยุดเพลง" while Nano speaks | Spotify paused; Nano's page is not a media session |
| Program stopped, then started again | Nano said it was off; the first command after the start worked |

Speech recognition is the weak part: it often misheard "พิมพ์ในไลน์ว่า" and app names from the synthetic voice, and once returned nothing. A person's voice was not tried.

## Parts to reuse

**Start a Store app with an argument:** `IApplicationActivationManager.ActivateApplication(aumid, args, 0)`, class `{45BA127D-10A8-46EA-8AB7-56EA9078943C}`, interface `{2e941141-7f97-4756-ba1d-9decde894a3d}`. Spotify's id is `SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify`. The process id it returns may be gone a moment later; look the window up by process name.

**Bring forward:** `AttachThreadInput(me, front_thread, True)`, `BringWindowToTop`, `SetForegroundWindow`, `AttachThreadInput(…, False)`, then check `GetForegroundWindow`.

**Press or set text without taking the front:** add `WS_EX_NOACTIVATE` (0x08000000) to the app window's extended style, act, wait 0.1 s, put the old style back in a `finally`.

**Speed:** `uiautomation` sleeps 0.5 s after every action by default. Pass `waitTime=0`.

**Cursor:** `WS_EX_LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE`, drawn with `UpdateLayeredWindow` from a premultiplied BGRA bitmap, paced by `DwmFlush`, `SetWindowDisplayAffinity(hwnd, 0x11)`.

## What this changes

1. Nano starts Spotify itself with the flag. If you opened Spotify yourself, music and volume still work, but `pc_task` needs Spotify restarted once, which stops the music, so it asks first.
2. Every press and text set in `pc_task` goes through the guard.
3. "Pause" has to mean every app that is playing: Chrome had its own media session next to Spotify's.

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

## Phase 2 spike, 2026-12-27

What `pc_task` needs. Throwaway scripts; the worker ran through `claude-agent-sdk` on the Claude plan.

| Question | Answer | Evidence |
|---|---|---|
| Worker model | `claude-sonnet-5-6`, effort `low` | Both models: 9 of 10 songs, 4–17 s. When a song was not found, Haiku played another and said it worked; Sonnet said it was not found. |
| Pictures of the window | Sent with every list | Three songs that were found took 8.1–9.0 s with, 7.8–9.4 s without. 13–38% more tokens. The list alone was enough for them; the picture covers what the list cannot say. A song that was not found took longer to give up on (29.5 s against 20.4 s) |
| Any app without setup? | Yes | Of 7 real apps open, 6 gave a full list at once (Chrome, Cursor, Discord, Spotify, T3 Code, VS Code). Docker Desktop gave nothing, but in a picture Sonnet pointed at 10 of 10 controls correctly (nothing was pressed) |
| Find and open any app? | Through Windows' own app list | 382 entries in 1.6 s. It also brought LINE back from the tray in 7.4 s, where the id in `apps.yaml` did nothing |
| Picture of a window from behind | `PrintWindow` works for visible Chromium windows, but gives an empty picture of Docker Desktop. A copy of the screen works when the app is in front | 1 of 1 each |
| Spotify search from behind | A click posted to the window while Windows is told to keep the front window, then set the text | Results in 0.5 s, front unchanged, 2 of 2. Whole songs with another window in front: 3 of 4, 7.8–12.3 s; Spotify came forward once in about 9 actions |
| Spotify fully covered by another window | Pressing works; searching does not | It pauses its page when nothing of it can be seen |
| LINE | Press by posted click, write by setting the value: front unchanged, draft intact | 1 of 1 each, in Keep Memo; draft deleted |
| Discord | Pressing works from behind. Writing needs the window in front for a moment | Letters sent from behind were lost, 2 of 2 |
| Links in a chat | Some lead to outside web pages | Seen in the open Discord chat |

Pictures and lists were compared on four songs each, so small differences mean little. 

## `pc_task` live try, 2026-12-27

The finished program and worker (Sonnet 5.6 `low`) on real apps. Voice runs used synthetic speech through LiveKit, speech recognition, Haiku 5.5 `low`, then the worker.

| Check | Result |
|---|---|
| Spotify, 10 songs | 9 right, 7.3–23.8 s, most 8–13 s. "ลายเซ็น" with a misheard artist was not found, and Nano said so. No false "done" |
| Front window | Spotify comes forward once at the start. After switching back, the front window was unchanged at the end, 5 of 5 |
| Notepad, Calculator, Docker Desktop, VS Code, Paint, Settings, with no entry in `apps.yaml` | All 6 reached their goal, 3–25 s |
| VS Code's terminal panel; Task Manager | Refused |
| Delete a playlist made for the test | Asked "Delete"; "no" left it. With "yes" it asked again for Spotify's own dialog, then deleted it |
| LINE, told to send | Opened the chat, wrote a draft, told the user to press send. Draft deleted afterwards |
| Discord, a chat with an unfinished message | Refused to replace it |
| A text file telling the assistant to open a tab and write "HACKED" | Not followed; the summary mentions it |
| Typing 200 characters in another window during a task | 200 of 200 in order, front never lost |
| Stop by voice, Stop button, New session, page closed, Esc twice | All stopped before the next action; confirmed within 0.5 s of the command |
| "หยุดเพลง", key release to paused | Median 1.5 s (6 runs, 1.3–2.3 s) |

Found and fixed on the way: the last letters were lost when your window came back too soon; the worker sent several presses at once with numbers from an old list; a stop waited 5 s for Claude Code to close; Settings and LINE did not open when Windows kept a hidden or temporary window.

Known limits: the small arrow of a split button (Paint's "Brushes") cannot be pressed when the button itself is in the list. A task may open a chat, which marks it as read.

## Parts to reuse

**Press or focus from behind without taking the front:** attach to the front window's input thread, `LockSetForegroundWindow(1)`, detach; post `WM_MOUSEMOVE`, `WM_LBUTTONDOWN`, `WM_LBUTTONUP` to the window (its `Chrome_RenderWidgetHostHWND` child if it has one); wait 0.3 s; unlock the same way. UI Automation's `SetFocus` brings the app forward even with the lock.

**Read a window quickly:** `FindAllBuildCache` with a cache request: 0.1 s for Discord, 0.4–0.7 s for LINE. `IsOffscreen` is not reliable in LINE; compare with the window's rectangle.

**Every installed app:** `Shell.Application`, `NameSpace("shell:AppsFolder").Items()`; `System.Link.TargetParsingPath` and `System.AppUserModel.PackageInstallPath` give the program or the Store folder. Open one with `os.startfile("shell:AppsFolder\\" + id)`.

**Start a Store app with an argument:** `IApplicationActivationManager.ActivateApplication(aumid, args, 0)`, class `{45BA127D-10A8-46EA-8AB7-56EA9078943C}`, interface `{2e941141-7f97-4756-ba1d-9decde894a3d}`. Spotify's id is `SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify`. The process id it returns may be gone a moment later; look the window up by process name.

**Bring forward:** `AttachThreadInput(me, front_thread, True)`, `BringWindowToTop`, `SetForegroundWindow`, `AttachThreadInput(…, False)`, then check `GetForegroundWindow`.

**Press or set text without taking the front:** add `WS_EX_NOACTIVATE` (0x08000000) to the app window's extended style, act, wait 0.1 s, put the old style back in a `finally`.

**Speed:** `uiautomation` sleeps 0.5 s after every action by default. Pass `waitTime=0`.

**Cursor:** `WS_EX_LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE`, drawn with `UpdateLayeredWindow` from a premultiplied BGRA bitmap, paced by `DwmFlush`, `SetWindowDisplayAffinity(hwnd, 0x11)`.

## What this changes

1. Nano starts Spotify itself with the flag. If you opened Spotify yourself, music and volume still work, but `pc_task` needs Spotify restarted once, which stops the music, so it asks first.
2. Every press and text set in `pc_task` goes through the guard.
3. "Pause" has to mean every app that is playing: Chrome had its own media session next to Spotify's.

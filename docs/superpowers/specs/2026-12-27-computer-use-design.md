# Computer use for Nano: design

| | |
|---|---|
| Status | Approved 2026-12-27; updated the same day with the Spotify test (`docs/spikes/S7-pc-control.md`) |
| Branch | `feat/computer-use`, from `master` 9609f60 |
| Extends | `docs/design.md` (D10 MCP, D12 gate, D15 tool scaling, §5.3.1 Claude Code) |

Marks: **[You]** is something you decided. **[Proposal]** is my call, with the reason; change any of them.

## 1. What and why

You speak to Nano and it operates apps on this Windows PC, with its own visible cursor, so you can see what it is doing.

**Goals**
- [You] Open and switch apps, control music and volume, type dictated text, and do multi-step work inside an app.
- [You] Apps: music, work/coding, chat, browser. Anything else is refused.
- [You] Low-risk commands run at once. Sending mail and changing the calendar keep today's confirmation.
- [You] Nano has its own cursor on screen, separate from your mouse pointer.
- [You] Claude Code CLI is the main model.
- [You] You can keep using your mouse in other apps while Nano works.

**Non-goals**
- [You] A talk key that works in every app. You return to the Nano page to speak; the global key is the next project.
- Working inside web pages. Browsers can be opened and switched to; web work comes later through Playwright MCP.
- Terminal, file, registry or process tools. Apps running as administrator. macOS and Linux.

**It has failed if** it sends a message you did not approve, takes the mouse from you, types into the wrong app, or makes "pause the music" slower than reaching for the key.

## 2. Approaches

| | Shape | For | Against |
|---|---|---|---|
| A | Give Nano the Windows-MCP tools directly | Least code | Multi-step work hits the tool-step limit; our MCP client drops images; raw clicks reach a model that also reads mail |
| **B (picked by you)** | Nano sees two tools, `pc_quick` and `pc_task`; code checks every action | Fast simple commands, long work in the background | Needs a worker loop |
| C | Our own Windows program instead of Windows-MCP | Only the commands we write exist | We write reading and pressing ourselves |

**Change since you picked B: its Windows side is now C, because you chose a separate cursor.** Windows-MCP 0.9.1 does show a cursor, but it is a glow and label around your real mouse, which it moves to click. You would share one pointer, and after you take it back it waits until you have been idle for 10 seconds. You also have to return to the Nano page to speak, approve or stop. Our own program presses buttons through Windows' accessibility interface and draws Nano's cursor separately. The two-tool shape is unchanged. The cost is a small Windows program, about the role `services/host-stats` already has.

**Windows-MCP stays as the fallback.** Pressing without the mouse works in Spotify (§9). Discord and LINE are still to be tried. Where it fails, §4.4 says what happens.

Also considered: **Freefall** as the worker. It supports Claude through an API key only, not your Claude plan, and its offline risk check does not cover Thai script. We borrow its ideas: act inside one app through accessibility, fast path without a planner, Esc twice to stop.

## 3. Overview

```
 you speak ─► Nano agent (Docker) ── main Claude: conversation, mail, calendar
                 │
                 ├─ pc_quick ─────────────────────────┐
                 └─ pc_task ─► worker Claude           │   MCP over HTTP + token
                               observe → act → observe │   host.docker.internal:8091
                                     └─────────────────┤
                                                       ▼
                        services/pc-control (Windows, your user account)
                          allowlist · risk check · UI Automation · Nano cursor · Esc Esc
                                                       ▼
                                     Spotify, Discord, LINE, VS Code …
```

| Part | New or changed | Job |
|---|---|---|
| `services/pc-control/` | new | MCP server on `127.0.0.1:8091`. The only thing that touches Windows. Enforces the rules and draws the cursor. |
| `agent/nano/pc/` | new | The two tools, the worker, the announcer |
| Gate, session log, UI events | extended | Confirmations and history for PC actions |
| `web/` | extended | Task card with Stop, a "PC control" row in Connections |

The rules live in the Windows program, not only in the agent, because it sees the real button being pressed. A confused model cannot talk its way past it.

## 4. The two tools

**The split:** if the action is fully known from the words, it is `pc_quick`. If something on screen must be read before the next step is known, it is `pc_task`.

| You say | Call |
|---|---|
| หยุดเพลง | `pc_quick(action="media", command="pause")` |
| เบาเสียงหน่อย | `pc_quick(action="volume", command="down")` |
| เปิดวีเอสโค้ด | `pc_quick(action="open_app", app="vscode")` |
| พิมพ์ในวีเอสโค้ดว่า … | `pc_quick(action="type_text", app="vscode", text="…")` |
| หาเพลงของ Bodyslam ในสปอติฟายแล้วเปิด | `pc_task(app="spotify", goal="…")` |
| หยุดก่อน (while a task runs) | `pc_quick(action="stop_task")` |

How the model knows:
1. The tool descriptions state the split, with Thai examples.
2. `app`, `action` and `command` are fixed lists. The app list comes from the Windows program at connect, with Thai spellings, because the ASR writes app names in Thai script.
3. Code validates every call. An invalid one is not run; the reply says why and which tool fits.

With these two, the agent has 12 tools plus confirm/cancel, which is exactly the D15 limit. The next integration needs the router.

### 4.1 `pc_quick`

| Action | Behaviour |
|---|---|
| `open_app` | Starts the app or brings it forward |
| `media` | `play`, `pause`, `next`, `previous`, through Windows' media session. It is explicit, so "pause" never starts paused music. `pause` pauses every app that is playing; `play` resumes what Nano last paused, else Windows' current one. If no session exists, Nano says nothing is playing. |
| `volume` | `up`, `down` (10 points), `mute`, `unmute`, `set` 0–100 |
| `type_text` | Brings the app forward and types where its text cursor already is. Max 1,000 characters. |
| `stop_task` | Stops the running task |

- **`type_text` needs an app name.** While you speak, the Nano page is in front, so "type here" has no target. If you don't name one, Nano asks.
- **`type_text` never presses Enter;** line breaks become spaces. Enter would send a chat message, or run a line if VS Code's terminal has focus.
- It refuses password fields and stops if another window comes to the front mid-text.

### 4.2 `pc_task`

1. The tool starts the work and **returns at once**, so you can keep talking. (Today a tool result is thrown away if you speak while it runs.)
2. A **worker Claude** loops: look at the app, act, look again, until done.
3. Nano speaks the result when you are not talking and it is not already speaking.

| Rule | Value [Proposal] |
|---|---|
| Tasks at once | 1; a second request asks whether to replace the first |
| Limits | 25 actions, 3 minutes (waiting for you doesn't count) |
| Stopped by | "หยุด", the Stop button, Esc twice, New session, closing the page |
| If unsure or stuck | Stops and says what it saw; never retries blindly |
| Speech | Start, questions and the result only. Progress is shown, not spoken: the Paxa plan allows 10 requests a minute. |

**The worker** is a separate Claude Code process through `claude-agent-sdk`, on your Claude plan, locked down like `ClaudeCodeLLM` (no shell, files, web, settings or saved sessions; it refuses to start if any other tool appears). It has only `observe`, `act` and `finish`, is tied to one app, and gets the goal, not the conversation. It cannot see mail or calendar tools.

- `observe` returns the app's window image and a numbered list of its buttons, fields and text.
- `act` takes a number from the latest list: `press`, `set_text`, `scroll`, or an allowed key. No screen coordinates.

Without a Claude sign-in, `pc_task` is not offered; `pc_quick` still works. When Settings uses OpenAI for conversation, `pc_task` still uses Claude, because a second worker engine is not worth building yet. **Model [Proposal]:** measure Haiku 5.5 and Sonnet 5.6 in the spike, then fix one.

### 4.3 What each app allows

| App | Open | Type | `pc_task` |
|---|---|---|---|
| Spotify | ✓ | ✓ | ✓ |
| Discord, LINE | ✓ | draft only | ✓, up to a draft; **you press send** |
| VS Code, Cursor | ✓ | ✓ | later |
| Docker Desktop | ✓ | – | later |
| Chrome, Edge | ✓ | – | through Playwright, later |

- **VS Code and Cursor wait [Proposal]:** their terminal, command palette and AI chat can run anything, which would undo the "no terminal" rule.
- **Docker Desktop waits:** its buttons were not readable by the way I tried, and it can delete containers.
- The list is `services/pc-control/apps.yaml`: id, name, Thai spellings, how to start it, process name, permissions. The program and the prompt both read it.

### 4.4 Apps that don't show their buttons

Apps built on a web engine (Spotify, Discord, VS Code, Docker Desktop) keep the button list off to save memory until something asks for it. Others never publish one. Nano tries these in order and stops at the first that works:

| | Way | Used for |
|---|---|---|
| 1 | Wake it, or start it with the accessibility switch on | Discord (wakes); Spotify (start switch) |
| 2 | The app's own shortcuts and links | Fixed actions only |
| 3 | Claude looks at the image; the click goes straight to that window, not through your mouse | Phase 2, if 1 and 2 fail |
| 4 | Your real mouse, briefly, through Windows-MCP | Only apps you allow |
| 5 | `pc_quick` only | Everything else |

- **With 3 and 4 the button's name is unknown,** so the word check in §6 cannot work. They are never used in chat apps, and every press asks first.
- **If you opened Spotify yourself,** it has no switch. Music and volume still work; typing into it does not. `pc_task` asks to restart Spotify once, because that stops the music.

## 5. Nano's cursor

```
        ◤   ╭───────────────────╮
            │ กำลังค้นหาเพลง       │
            ╰───────────────────╯
```

A separate cursor: a solid teal arrow (`#45d6cf`, the web page's accent) without an outline, a small rounded dark label, and a soft shadow. **[You]** Minimal, and the label does not say "นาโน". It is drawn over everything, clicks pass through it, and it never takes focus. Your own mouse pointer does not move.

| Moment | What you see |
|---|---|
| Task starts | Fades in at the app's centre |
| Going to a button | Glides there in about 0.25 s; the press waits for it to arrive |
| Press | One ripple |
| Typing | Sits at the field, label "กำลังพิมพ์" |
| Thinking | Soft pulse in place |
| Waiting for you | Amber `#ffb454`, "รอยืนยันที่หน้า Nano" |
| Done / stopped / failed | Short label, fades out in 1 s |
| `pc_quick` open or type | Appears briefly at the app or field |
| Music and volume | No position on screen, so a small label at the bottom centre for 1 s |

- **Pressing never pulls the app forward.** Apps try to come to the front when pressed; the program blocks that for the moment of the press, so your typing elsewhere is not interrupted.
- The app comes to the front once, when a task starts. If you cover it, Nano keeps working but the cursor hides, so it never points at the wrong window; a label at the bottom centre remains.
- It is left out of screen captures so Nano never sees its own cursor. Screen recordings and shared screens won't show it either.
- `pc_quick` never waits for the animation.
- Works across monitors and display scaling. Respects Windows' "animation effects" setting: when off, it jumps instead of gliding.

## 6. Safety

**Always refused, by the Windows program:** apps outside the list; password fields; windows that belong to another process; administrator windows; Win, Alt+F4 and other system keys; send buttons, and Enter in the message box, in chat apps.

**Asks first,** through the existing gate (voice or buttons, 60 s, then cancelled):
- names meaning delete, remove, leave, block, buy, pay, subscribe, post, share, log out, call, in Thai and English;
- buttons with no readable name;
- `type_text` or `pc_task` in the same turn that Nano read mail **[Proposal]**: mail can carry hidden instructions, so Nano must not act on the PC because of it without asking.

The program raises the question itself, using the button's real name, over MCP elicitation. `ElicitingMCPServerHTTP` and the gate's elicitation entry already exist for this. The model never sees or answers it.

**Limits of this:** the word check depends on how the app names its buttons. An icon labelled misleadingly can get through. That is why chat sending is blocked outright and the app list starts small.

**App content is untrusted.** Chat messages can contain instructions. The worker is told so and has no tool that reaches beyond its app. Its result reaches the main Claude marked as untrusted data, as mail is today.

**Stopping:** Esc twice within a second works in any app. It takes effect before the next action; one already sent to Windows cannot be recalled.

**Access:** the program listens on this machine only and needs a random token (`NANO_PC_TOKEN` in `.env`). It rejects requests from web pages (Origin and Host checks). It runs as you, not as administrator.

**Privacy:** `pc_task` sends images of that one app's window, and its text, to Anthropic. An open chat is included. `pc_quick` sends no image. Images are not saved. The session log keeps the goal, each action and button name, the outcome and timings; text typed by a task is logged as its length only.

## 7. When things go wrong

| Situation | Behaviour |
|---|---|
| Program not running | Connections shows "PC control: Offline"; Nano says so; everything else works |
| App not installed or slow to open | Waits 10 s, then says it did not open |
| Windows refuses to bring an app forward | The taskbar flashes; Nano says so; nothing is typed |
| Button list is stale | The action is refused; the worker looks again |
| App shows no readable buttons | §4.4; if nothing there applies, the task ends with a clear message |
| Connection lost during an action | Never replayed; the task ends and says the last step is uncertain |
| Claude limit reached | Task ends and says so; the conversation shows today's `llm_limit` message |
| Agent restarts | The program sees the connection drop, stops, and hides the cursor |

## 8. On the Nano page

- A task card at the top of the right column: app, goal, current step, count, **Stop**. Afterwards it moves into the conversation, as approvals do.
- "PC control" in Connections: online or offline.
- Tool steps in plain words ("Paused the music").

New event `pc_task {id, app, goal, state, step, steps_done}`, states `running / waiting / done / failed / stopped`; new RPC `stop_pc_task`; new health component `pc`.

## 9. Evidence so far

Checks on this PC, 2026-12-27. Spotify was operated for real; the others were only read. Details in `docs/spikes/S7-pc-control.md`.

| Check | Result |
|---|---|
| Installed | Spotify, LINE (Store apps), Discord, VS Code, Cursor, Docker Desktop, Chrome, Edge |
| Chrome | 77–108 pressable elements per window, read in under 0.5 s |
| Discord | Empty at first (12 elements); once woken, 1,194 elements, 92 pressable, 1.1 s |
| Docker Desktop | 14 elements, none pressable, also after waking it; the start switch was not tried |
| Spotify | Hidden until started with the switch; then search and play worked without the mouse |
| Music commands | Play, pause and next: each under 10 ms, 4 of 4 |
| Bringing an app forward | 10 of 10 |
| Pressing without taking the front | 16 of 16 with the guard |
| Thai typing | 13 of 13 intact in Spotify; the run stopped before 20. The finished program: 20 of 20 in the test app |
| Separate cursor | About 7 ms a frame. Right place, clicks pass through, absent from captures and the front window unchanged on all three monitors |
| Thai phrases to the right command | 40 phrases, two runs each: Haiku 5.5 39 and 40, Luna 39 and 39 |
| Agent container to the program | App list works with the token; 401 without or with a wrong one; 403 with a web page's Origin |
| Docker reaching a Windows program on this machine only | Already used by `host-stats` (`host.docker.internal:8090`) |

| "หยุดเพลง" by voice, key release to music stopped | Haiku 5.5 `low`: median 1.1 s (10 runs, 1.0–1.5 s). Sonnet 5.6 `medium`: median 1.5 s (10 runs, 1.3–2.0 s) |
| Real apps by voice | Opened 7 of 8; Edge only by direct command. Dictation intact in all five typing apps |

The voice runs used synthetic speech, not a person. Details in S7.

**Not tested:** a person's voice; the worker's model.

## 10. Order of work

**Phase 0: spike (throwaway).** The answers can change this design.

| Question | Pass | If not |
|---|---|---|
| Can a background program bring an allowed app forward? **Passed.** | 10 of 10 | Rethink `open_app` and `type_text` first |
| Does Thai text arrive intact in VS Code, Discord, LINE? | 20 of 20 phrases | Paste through the clipboard and restore it |
| Do Spotify, Discord, LINE press without moving the mouse? **Spotify passed.** | Search and play works; a draft works | §4.4; you choose between the shared mouse and `pc_quick` only |
| Is a cursor window smooth, click-through and absent from captures? **Passed on one monitor.** | Yes on every monitor | Simpler static marker |
| Haiku or Sonnet for the worker? | "Find and play a song" 8 of 10, in 30 s or less | Reconsider `pc_task` |

**Phase 1: `pc_quick` and the cursor.** Useful alone. Includes the program, app list, token, Connections row, Esc twice.

**Phase 2: `pc_task`.** Worker, confirmations, task card, spoken results. Spotify first, then Discord and LINE.

Each phase gets its own plan, and ends with you trying it.

## 11. Done means

- "หยุดเพลง" stops the music within 2 s of releasing the talk key, median, on Haiku 5.5 `low`.
- The right tool and arguments on at least 95% of about 40 Thai phrases, on Haiku 5.5 and Luna, including phrases that need neither tool.
- Automated tests show that no risky action runs without an approval, chat send is always refused, unlisted apps are always refused, and nothing is replayed after a lost connection.
- During a task you can use your mouse and keyboard in another app without interference.
- Mail, calendar and voice tests still pass.

Tests use a small Windows test app with known buttons (including Thai "ส่ง", "ลบ", a password field and an unnamed icon), never your real accounts. Real-app checks are done by hand with you.

## 12. Left to the builder

Libraries for UI Automation, media, volume and drawing (Python 3.12 preferred, as in the agent); process and thread layout; exact wording of labels and prompts; image size; how the element list is trimmed. Starting it follows `host-stats`: a background command, plus a Startup shortcut you add if you want it at sign-in.

**Merge note:** `master` has uncommitted speech-recognition work touching `agent/nano/main.py`, `config.py`, `docs/design.md` and `.env.example`. This branch touches the same files, so rebase after that lands. `docs/design.md` is updated when each phase ships.

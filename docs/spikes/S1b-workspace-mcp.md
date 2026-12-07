# S1b — `workspace-mcp` (taylorwilsdon/google_workspace_mcp) as the Google layer

**Status: PASS.** Run 2026-12-07 after S1 showed Google's own Gmail MCP hiding all received mail. You chose Option B (this server). Tool list: [S1b-workspace-mcp-tools.json](S1b-workspace-mcp-tools.json) (22 tools, your address replaced by `<user_email>`).

## How it was run

`uvx --from workspace-mcp==2.8.0 workspace-mcp --single-user --transport streamable-http --permissions gmail:readonly+drafts+send calendar:full contacts:readonly`

- Version 2.8.0 (released 2026-11-29; 2.9.0 came out the day before the run). It listened on `127.0.0.1:8000/mcp` in the spike (Docker was stopped, so the ASR container was not using that port); **v1 uses port 8001** (`WORKSPACE_MCP_PORT=8001`) because the ASR container publishes 8000 and uses the same Desktop OAuth client JSON (`GOOGLE_CLIENT_SECRET_PATH`) with redirect `http://localhost:8000/oauth2callback` (v1: `:8001`).
- `--permissions` narrows the consent to what the design needs: Calendar full, Gmail read + drafts + send, Contacts read-only (scopes `calendar`, `calendar.events`, `gmail.readonly`, `gmail.compose`, `gmail.send`, `contacts.readonly`, `contacts.other.readonly`, userinfo, openid). Without it the server asks for 14 scopes including `gmail.modify`, `gmail.settings.basic` and full Contacts.
- Sign-in: the first tool call returns "ACTION REQUIRED" with a Google consent URL; after approving in the browser, the retry works. The credentials (refresh token included) are stored as a JSON file under `~/.google_workspace_mcp/credentials/`. I did not check whether the file is encrypted (it holds `token` and `refresh_token` keys as strings).
- Setting `USER_GOOGLE_EMAIL` makes the `user_google_email` argument optional on every tool. Without it, every tool requires it (the agent would have to pass it, and it would appear in every tool's schema).

## Results

| Check | Result |
|---|---|
| **Received mail visible** | **Yes.** `in:inbox newer_than:30d` returned 10 messages from 7 different sender domains. Google's own MCP returned 1 of 20 |
| Search (message IDs only) | 0.56 s |
| Batch metadata for 10 messages (subject, from, date) | 0.49 s |
| One full message body | 0.9 s |
| "List my recent mail with subjects" | **one call with `include_headers=true`: 1.26 s** (subject, from, date, labels); or 2 calls (search, then batch), about 1.05 s. Google's MCP returned this in one 0.9 s call, but only your own mail |
| `search_contacts "<contact>"` | 0.28–0.67 s; found the contact with a **phone number and no email address**. A one-letter misspelling finds nothing |
| `get_events` (2026-12-07 to 2026-12-31) | 0.5 s, 2 events with weekday annotations |
| `list_calendars` | 0.47 s, 9 calendars (this one failed with Google's MCP because of a data-protection policy) |
| Tools offered (permissions above) | 22: Gmail 9 (`search_gmail_messages`, `get_gmail_message_content`, `get_gmail_messages_content_batch`, `get_gmail_thread_content`, `get_gmail_threads_content_batch`, `get_gmail_attachment_content`, `draft_gmail_message`, `send_gmail_message`, `list_gmail_labels`), Calendar 8 (`get_events`, `manage_event`, `query_freebusy`, `list_calendars`, `manage_calendar`, `manage_out_of_office`, `manage_focus_time`), Contacts 5, plus `start_google_auth` |
| Elicitation | The server declares none (the README doesn't mention it); the confirm gate wraps the write tools itself |

## Differences from Google's MCP that matter for v1

- **Write tools are action-multiplexed:** `manage_event(action=create|update|delete…)` and `manage_contact`, not separate create/update/delete tools. The confirm gate (§7) must inspect `action` to decide what needs approval and how to word it.
- **Searching mail** returns IDs only unless `include_headers=true`; bodies need a second call. Message bodies are long (a promotional email was about 7,000 characters), so the loader must trim results hard.
- **Large schemas and risky defaults:** `manage_event` has about 35 parameters (Meet, conference, attachments, recurrence…); v1 should expose a trimmed wrapper schema to the model. `send_updates` defaults to "all" (an event with attendees emails them) and `send_gmail_message` appends your signature by default; the gate summary must say who will be notified.
- **No Google-side data-protection filter** is applied: the agent sees full received mail, which raises the weight of the confirm gate and of keeping prompts free of injected instructions from email bodies. Treat message text as untrusted data.
- **The server has no authentication in single-user mode.** Anything on the machine that can reach `127.0.0.1:8000` (v1: 8001) can read your mail and calendar. v1 keeps it bound to localhost (or a private compose network) and out of any published port.
- It is an extra process to run and update. The package is community-maintained and releases every few days; pin the version.

## Decisions for the design

- D11 becomes `workspace-mcp` (pinned), with Google's own Calendar and People MCP no longer used. One server covers Gmail, Calendar and Contacts.
- Google OAuth moves out of `api/`: this server owns the sign-in and token refresh, so the `/connections/google/*` flow, the encrypted SQLite refresh token and `GET /internal/google/access-token` are no longer needed. The Connections page becomes a status view plus a "connect" action that opens the consent URL.
- Agent config: one MCP server entry at `http://127.0.0.1:8001/mcp` (v1 port), `USER_GOOGLE_EMAIL` set in the server's environment, 10 allowed tools (`get_events`, `query_freebusy`, `manage_event`, `search_gmail_messages`, `get_gmail_message_content`, `get_gmail_messages_content_batch`, `get_gmail_thread_content`, `draft_gmail_message`, `send_gmail_message`, `search_contacts`) and write tools `manage_event`, `draft_gmail_message`, `send_gmail_message`.
- Contact lookup still needs a spelling fallback and a fallback when a contact has no email address (ask for it).

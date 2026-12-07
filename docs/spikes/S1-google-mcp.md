# S1 — Google's official MCP servers with a personal Gmail account

**Status: PARTIAL PASS — Calendar and People work; Gmail connects and sends but hides all mail you received.** Run 2026-12-07 with `uv run --group spikes python -m spikes.s1_google_mcp --contact "<contact>"` plus three small probe scripts. The tool list is in [S1-google-tools.json](S1-google-tools.json) (42 tools; no account data).

## What worked

| Check | Result |
|---|---|
| OAuth with a Desktop-type client, loopback redirect on port 8765, scopes `calendar.events`, `calendar.readonly`, `gmail.readonly`, `gmail.compose`, `gmail.send`, `contacts.readonly`, `userinfo.email` | Works; the token is cached in `secrets/google_token.json` (gitignored) |
| MCP connect (streamable HTTP, `Authorization: Bearer`) | Calendar 1.1 s, Gmail 1.9–2.0 s, People 0.8 s |
| Tools offered | Calendar 9, Gmail 30, People 3 |
| `calendar.list_events` with `startTime` / `endTime` | 0.5–0.6 s; returned two events for the rest of December and none for today |
| `calendar.search_events` with a Thai query ("ประชุม") | 0.6 s, returned events (semantic search) |
| `people.search_contacts` "<contact>" | 0.25–0.5 s; found the contact, returned `{"results":[{"name":"<contact>"}]}` with **no email address** (that contact may have none stored). Lowercase "<contact>" matched; the misspelling "<misspelling>" returned `{}`, so there is no fuzzy match |
| `gmail.send_message` to yourself | 0.7 s; arrived (verified by a search 5 s later) |
| Elicitation | **0 elicitation requests.** `send_message` sent immediately with no confirmation request. The agent's confirm gate (§7) is therefore the only approval step; nothing comes from Google's side |

## What didn't work, and what I changed

1. **The People endpoint in the plan was wrong.** `peoplemcp.googleapis.com` returns 404. The working URL is `https://people.googleapis.com/mcp/v1` (fixed in the script).
2. **`search_directory_people` fails for personal accounts** (Workspace only). Use `search_contacts`. There is also `get_user_profile`.
3. **Argument names differ from my S3 mock tools.** `list_events` takes `startTime`, `endTime`, `pageSize`, `fullText`, `orderBy`, `timeZone`. Times must be local ISO with **no UTC offset and no trailing `Z`** unless the user states a zone. `suggest_time` requires `attendeeEmails`, `startTime`, `endTime`. `search_events` requires `query` and searches only the primary calendar. `create_event` requires `summary`, `startTime`, `endTime`.
4. **There is no `get_profile` in Gmail.** The account email comes from the OIDC userinfo endpoint or from People's `get_user_profile`.
5. **`calendar.list_calendars` fails** with "one or more calendars are restricted by DLP or grounding policies". Don't expose it.

## Blocker: Gmail returns only mail you sent

Every `gmail.search_threads` response says `omittedContent: DATA_PROTECTION_POLICY` and hides most of the matches:

| query | threads returned | estimate | omitted |
|---|---|---|---|
| `in:inbox` | 1 | 201 | 19 |
| `newer_than:30d` | 1 | 201 | 19 |
| `newer_than:1d` | 1 | 7 | 6 |
| `in:sent` | 9 | 201 | 11 |
| `is:unread`, `older_than:365d`, `category:promotions`, `from:google.com` | 0–1 | 201 | 19–20 |

Looking at the metadata only (no subjects), the visible threads were **all messages sent from this account**, including the test email. No message from another sender came back. "Do I have an email from the boss yesterday?" would therefore always answer "no". I can't tell the cause: I found no documentation for `DATA_PROTECTION_POLICY` in the Gmail MCP reference, only a [user report on the Cursor forum](https://forum.cursor.com/t/gmail-plugin-search-threads-omits-some-inbox-threads-get-thread-permission-denied-while-get-message-works/176583) of `search_threads` silently omitting inbox threads, which looks deliberate on Google's side. It may depend on the account type, the OAuth app's verification state, or a Google-side policy for received mail.

Options for v1 (your call, see the summary): (a) read mail through the Gmail REST API with our own tools (same token, `gmail.readonly`) and keep the MCP only for drafts and sends; (b) the `workspace-mcp` fallback already listed in the design risks; (c) drop mail reading for v1 and keep calendar, contacts and sending. I have not yet checked whether the REST API shows the omitted mail.

## Decisions for the design

- Calendar and People go through Google's MCP as planned, with the corrected endpoint, tool names and argument shapes.
- The confirm gate wraps `create_event`, `update_event`, `delete_event`, `send_message`, `reply`, `create_draft`; Google sends no elicitation requests, so the wrapper path is the main path.
- Time arguments are local, without an offset; the agent's prompt carries today's date and the time zone.
- Contact lookup needs a spelling fallback because there is no fuzzy match (try ASR variants, or list contacts and match in code).

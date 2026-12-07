"""Spike S1 — Google's official Workspace MCP servers with a personal account.

Prereq (user): secrets/google_client_secret.json from Google's "Quick setup
for personal use" (see plan Task 9 Step 4). Endpoints/scopes from the guide.

    uv run --group spikes python -m spikes.s1_google_mcp --contact "<name>"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time

import requests
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from livekit.agents.llm.mcp import MCPToolset
from livekit.agents.llm.tool_context import get_raw_function_info

from nano.mcp.eliciting import ElicitDecision, ElicitingMCPServerHTTP, ElicitRequest

ROOT = Path(__file__).resolve().parents[2]
TOKEN = ROOT / "secrets" / "google_token.json"
TOOLS_OUT = ROOT / "docs" / "spikes" / "S1-google-tools.json"

# Endpoints per Google's MCP config guide; override with --<name>-url if the guide differs.
SERVERS = {
    "calendar": "https://calendarmcp.googleapis.com/mcp/v1",
    "gmail": "https://gmailmcp.googleapis.com/mcp/v1",
    "people": "https://people.googleapis.com/mcp/v1",
}
SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/contacts.readonly",
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
]


def credentials(client_secret: Path) -> Credentials:
    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), SCOPES)
        creds = flow.run_local_server(port=8765, open_browser=True)
    TOKEN.parent.mkdir(exist_ok=True)
    TOKEN.write_text(creds.to_json())  # gitignored; never printed
    return creds


elicitations: list[dict] = []


def minimal_content(schema: dict | None) -> dict | None:
    if not schema:
        return None
    out = {}
    for name, prop in (schema.get("properties") or {}).items():
        t = prop.get("type")
        if "enum" in prop:
            out[name] = prop["enum"][0]
        elif t == "boolean":
            out[name] = True
        elif t in ("integer", "number"):
            out[name] = 0
        else:
            out[name] = "yes"
    return out


async def log_and_accept(req: ElicitRequest) -> ElicitDecision:
    elicitations.append({"server": req.server_id, "message": req.message, "schema": req.requested_schema})
    print(f"  [elicitation] {req.server_id}: {req.message!r} schema={json.dumps(req.requested_schema, ensure_ascii=False)}")
    return ElicitDecision("accept", minimal_content(req.requested_schema))


async def open_toolset(name: str, url: str, token: str) -> MCPToolset:
    srv = ElicitingMCPServerHTTP(
        url,
        server_id=name,
        on_elicit=log_and_accept,
        transport_type="streamable_http",
        headers={"Authorization": f"Bearer {token}"},
        client_session_timeout_seconds=30,
        timeout=15,
    )
    return await MCPToolset(id=name, mcp_server=srv).setup()


def find(ts: MCPToolset, *names: str):
    by = {get_raw_function_info(t).name: t for t in ts.tools}
    for n in names:
        if n in by:
            return n, by[n]
    raise KeyError(f"none of {names} in {sorted(by)}")


async def timed(label: str, coro):
    t0 = time.perf_counter()
    try:
        out = await coro
        ms = (time.perf_counter() - t0) * 1000
        print(f"OK   {label} ({ms:.0f} ms): {str(out)[:300]}")
        return out, ms, None
    except Exception as e:  # noqa: BLE001
        ms = (time.perf_counter() - t0) * 1000
        print(f"FAIL {label} ({ms:.0f} ms): {type(e).__name__}: {str(e)[:300]}")
        return None, ms, e


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--contact", required=True)
    for n in SERVERS:
        ap.add_argument(f"--{n}-url", default=SERVERS[n])
    args = ap.parse_args()
    secret = ROOT / os.environ.get("GOOGLE_CLIENT_SECRET_PATH", "secrets/google_client_secret.json")
    creds = credentials(secret)
    email = None

    dump, toolsets = [], {}
    for name in SERVERS:
        url = getattr(args, f"{name}_url")
        ts, _, err = await timed(f"connect {name} {url}", open_toolset(name, url, creds.token))
        if err:
            continue
        toolsets[name] = ts
        raw = await ts._mcp_server._list_raw_tools()  # noqa: SLF001 — spike only
        for t in raw:
            dump.append({
                "server": name,
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
                "annotations": t.annotations.model_dump() if t.annotations else None,
            })
    TOOLS_OUT.write_text(json.dumps(dump, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {len(dump)} tools → {TOOLS_OUT}")

    if cal := toolsets.get("calendar"):
        n, tool = find(cal, "list_events", "search_events")
        today = time.strftime("%Y-%m-%d")
        await timed(f"calendar.{n} today", tool(raw_arguments={"startTime": f"{today}T00:00:00", "endTime": f"{today}T23:59:59", "pageSize": 10} if n == "list_events" else {"query": ""}))
    if gm := toolsets.get("gmail"):
        n, tool = find(gm, "search_threads", "search_messages")
        await timed(f"gmail.{n} newer_than:1d", tool(raw_arguments={"query": "newer_than:1d"}))
    if pp := toolsets.get("people"):
        names = [get_raw_function_info(t).name for t in pp.tools]
        # search_directory_people is Workspace-only (fails for personal accounts); use search_contacts
        cand = [x for x in names if x == "search_contacts"] or [x for x in names if "search" in x]
        if cand:
            n, tool = find(pp, *cand)
            await timed(f"people.{n} {args.contact!r}", tool(raw_arguments={"query": args.contact, "maxResults": 5}))
        else:
            print(f"people: no search tool among {names}")
    if gm:
        # the Gmail MCP has no get_profile tool: read the address from the OIDC userinfo endpoint
        email = requests.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": f"Bearer {creds.token}"}, timeout=15).json().get("email")
        if not email:
            raise SystemExit("could not read the account email from userinfo")
        subject = f"nano S1 elicitation test {int(time.time())}"
        n, tool = find(gm, "send_message")
        await timed("gmail.send_message to self", tool(raw_arguments={"to": [email], "subject": subject, "body": "Sent by the nano S1 spike."}))
        await asyncio.sleep(5)
        n, tool = find(gm, "search_threads", "search_messages")
        await timed("gmail verify delivery", tool(raw_arguments={"query": f'subject:"{subject}"'}))

    print(f"\nelicitations received: {len(elicitations)}")
    for e in elicitations:
        print(" ", json.dumps(e, ensure_ascii=False))
    for ts in toolsets.values():
        await ts.aclose()


if __name__ == "__main__":
    asyncio.run(main())

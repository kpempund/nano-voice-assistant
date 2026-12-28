"""Service health checks run concurrently with a strict timeout."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from websockets.asyncio.client import connect as ws_connect

Check = Callable[[], Awaitable[tuple[bool, str]]]


async def check_http(url: str, *, require_body: str | None = None, contains: str = "") -> tuple[bool, str]:
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(url)
    except Exception as exc:
        return False, str(exc).strip() or type(exc).__name__

    if resp.status_code != 200:
        return False, f"HTTP {resp.status_code}"
    if require_body is not None and resp.text.strip() != require_body:
        return False, "unexpected response"
    if contains not in resp.text:
        return False, "another program answers on this port"
    return True, "ok"


async def check_livekit(url: str) -> tuple[bool, str]:
    return await check_http(url, require_body="OK")


async def check_agent(url: str) -> tuple[bool, str]:
    """Its own page, not just any program on that port: a room without an agent never answers."""
    return await check_http(f"{url.rstrip('/')}/worker", contains='"worker_type"')


async def check_asr(ws_url: str) -> tuple[bool, str]:
    try:
        async with ws_connect(
            ws_url,
            subprotocols=["realtime"],
            open_timeout=2.0,
            ping_interval=None,
        ) as ws:
            raw = await asyncio.wait_for(ws.recv(), timeout=2.0)
            event = json.loads(raw)
    except Exception as exc:
        return False, str(exc).strip() or type(exc).__name__

    if isinstance(event, dict) and event.get("type") == "session.created":
        return True, "reachable"
    return False, f"unexpected event: {event.get('type') if isinstance(event, dict) else 'invalid'}"


async def _run_single(name: str, check: Check, timeout_s: float) -> tuple[str, dict[str, Any]]:
    try:
        async with asyncio.timeout(timeout_s):
            ok, detail = await check()
            return name, {"ok": bool(ok), "detail": detail}
    except TimeoutError:
        return name, {"ok": False, "detail": "timeout"}
    except Exception as exc:
        return name, {"ok": False, "detail": str(exc).strip() or type(exc).__name__}


async def gather_health(checks: dict[str, Check], *, timeout_s: float = 2.0) -> dict[str, Any]:
    """Run all component health checks concurrently with per-check timeouts."""
    results = await asyncio.gather(
        *(_run_single(name, fn, timeout_s) for name, fn in checks.items())
    )
    return {"components": dict(results)}

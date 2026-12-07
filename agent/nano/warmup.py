"""Start-up warm-ups: the ASR container loads its model on the first connection (~tens of seconds)."""

from __future__ import annotations

from websockets.asyncio.client import connect


async def warm_asr(ws_url: str, *, open_timeout_s: float = 60.0) -> tuple[bool, str]:
    """Open and close one realtime session so the first real turn does not pay the cold start."""
    try:
        async with connect(
            ws_url, subprotocols=["realtime"], open_timeout=open_timeout_s, ping_interval=None,
        ):
            pass
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"[:200]
    return True, "connected"

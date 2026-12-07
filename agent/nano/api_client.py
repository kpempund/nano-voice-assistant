"""HTTP client helpers for talking to nano-api."""

from __future__ import annotations

import logging

import aiohttp

logger = logging.getLogger("nano")


async def fetch_display_name(
    api_url: str,
    fallback: str,
    *,
    timeout_s: float = 1.0,
) -> str:
    """Fetch user display_name from GET {api_url}/settings, falling back cleanly on any failure."""
    url = f"{api_url.rstrip('/')}/settings"
    timeout = aiohttp.ClientTimeout(total=timeout_s)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    logger.info(
                        "GET %s returned HTTP %s; using fallback display name",
                        url,
                        resp.status,
                    )
                    return fallback
                data = await resp.json()
    except Exception as exc:
        logger.info(
            "Could not fetch display name from %s (%s); using fallback",
            url,
            exc,
        )
        return fallback

    name = data.get("display_name") if isinstance(data, dict) else None
    if isinstance(name, str) and name:
        return name
    return fallback

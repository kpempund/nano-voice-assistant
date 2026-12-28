"""HTTP client helpers for talking to nano-api."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace

import aiohttp

logger = logging.getLogger("nano")


@dataclass(frozen=True)
class UserSettings:
    """The part of the Settings page the agent uses; nano-api validates the values."""

    display_name: str = ""
    llm_provider: str = "openai"
    openai_model: str = "gpt-6-luna"
    claude_model: str = "claude-haiku-5-5"
    efforts: dict[str, str] = field(default_factory=dict)  # model -> reasoning effort
    tts_provider: str = "paxa"
    particle: str = "ครับ"
    stt_provider: str = "typhoon"
    stt_boost: tuple[str, ...] = ()

    @property
    def model(self) -> str:
        return self.claude_model if self.llm_provider == "claude_code" else self.openai_model

    @property
    def effort(self) -> str:
        return self.efforts.get(self.model, "low")


async def fetch_user_settings(
    api_url: str,
    fallback: UserSettings,
    *,
    timeout_s: float = 1.0,
) -> UserSettings:
    """Read GET {api_url}/settings; anything missing or unreachable keeps the fallback value."""
    url = f"{api_url.rstrip('/')}/settings"
    timeout = aiohttp.ClientTimeout(total=timeout_s)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    logger.warning("GET %s returned HTTP %s; keeping %s", url, resp.status, fallback)
                    return fallback
                data = await resp.json()
    except Exception as exc:
        logger.warning("could not fetch %s (%s); keeping %s", url, exc, fallback)
        return fallback

    if not isinstance(data, dict):
        return fallback
    known = {
        name: data[name]
        for name in ("display_name", "llm_provider", "openai_model", "claude_model", "tts_provider", "particle", "stt_provider")
        if isinstance(data.get(name), str) and data[name]
    }
    if isinstance(data.get("efforts"), dict):
        known["efforts"] = data["efforts"]
    if isinstance(data.get("stt_boost"), list):
        known["stt_boost"] = tuple(w for w in data["stt_boost"] if isinstance(w, str))
    return replace(fallback, **known)

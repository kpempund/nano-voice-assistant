"""HTTP client helpers for talking to nano-api."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace

import aiohttp

logger = logging.getLogger("nano")


class SettingsUnavailable(RuntimeError):
    """nano-api did not give the settings."""


@dataclass(frozen=True)
class UserSettings:
    """The part of the Settings page the agent uses; nano-api validates the values."""

    display_name: str = ""
    llm_provider: str = "openai"
    openai_model: str = "gpt-6-luna"
    claude_model: str = "claude-haiku-5-5"
    efforts: dict[str, str] = field(default_factory=dict)  # model -> reasoning effort
    tts_provider: str = "paxa"
    paxa_voice: str = "kaprao"
    wayu_voice: str = "f_young_warm"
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
    strict: bool = False,
) -> UserSettings:
    """Read GET {api_url}/settings; anything missing keeps the fallback value. So does an
    unreachable api, unless `strict`, which raises `SettingsUnavailable`."""
    url = f"{api_url.rstrip('/')}/settings"
    timeout = aiohttp.ClientTimeout(total=timeout_s)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    raise SettingsUnavailable(f"HTTP {resp.status}")
                data = await resp.json()
        if not isinstance(data, dict):
            raise SettingsUnavailable("not a settings object")
    except Exception as exc:
        if strict:
            raise SettingsUnavailable(f"could not read the settings: {exc}") from exc
        logger.warning("could not fetch %s (%s); keeping %s", url, exc, fallback)
        return fallback

    known = {
        name: data[name]
        for name in ("display_name", "llm_provider", "openai_model", "claude_model", "tts_provider", "paxa_voice", "wayu_voice", "particle", "stt_provider")
        if isinstance(data.get(name), str) and data[name]
    }
    if isinstance(data.get("efforts"), dict):
        known["efforts"] = data["efforts"]
    if isinstance(data.get("stt_boost"), list):
        known["stt_boost"] = tuple(w for w in data["stt_boost"] if isinstance(w, str))
    return replace(fallback, **known)


async def refresh_user_settings(
    api_url: str, current: UserSettings, *, default_name: str, strict: bool
) -> UserSettings:
    """The settings for a running agent. A display name that was cleared goes back to
    `default_name`, not to the one in use."""
    try:
        return await fetch_user_settings(
            api_url, replace(current, display_name=default_name), strict=True
        )
    except SettingsUnavailable as exc:
        if strict:
            raise
        logger.warning("%s; keeping %s", exc, current)
        return current

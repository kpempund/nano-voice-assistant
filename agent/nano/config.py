"""Runtime settings loaded from environment variables (and the repo-root .env)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(RuntimeError):
    """Raised when a required setting is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    # repr=False: keys must not end up in logs or tracebacks
    openai_api_key: str = field(repr=False)
    paxa_api_key: str = field(repr=False)
    tokenme_api_key: str = field(default="", repr=False)  # optional: only the S2/S3 baseline spikes and the TokenMe fallback use it
    tokenme_base_url: str = "https://api.tokenme.limited/api/v1"
    user_agent: str = "nano-voice-assistant/0.1.0"
    livekit_url: str = "ws://localhost:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = field(default="secret", repr=False)
    asr_ws_url: str = "ws://localhost:8000/v1/realtime"
    asr_latency_ms: int = 1040
    workspace_mcp_url: str = "http://127.0.0.1:8001/mcp"
    api_url: str = "http://127.0.0.1:8080"
    sessions_dir: str = str(_REPO_ROOT / "data" / "sessions")
    user_display_name: str = ""


_OPTIONAL_STR = (
    "tokenme_base_url", "livekit_url", "livekit_api_key", "livekit_api_secret", "asr_ws_url",
    "workspace_mcp_url", "api_url", "sessions_dir", "user_display_name",
)


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    if env is None:
        load_dotenv(_REPO_ROOT / ".env")
        env = os.environ

    required = {}
    for name in ("OPENAI_API_KEY", "PAXA_API_KEY"):
        value = env.get(name, "").strip()
        if not value:
            raise ConfigError(f"Missing required setting {name}")
        required[name] = value

    overrides: dict[str, object] = {
        name: env[name.upper()] for name in _OPTIONAL_STR if env.get(name.upper())
    }
    if latency := env.get("ASR_LATENCY_MS"):
        try:
            overrides["asr_latency_ms"] = int(latency)
        except ValueError as e:
            raise ConfigError(f"ASR_LATENCY_MS must be an integer, got {latency!r}") from e

    return Settings(
        openai_api_key=required["OPENAI_API_KEY"],
        paxa_api_key=required["PAXA_API_KEY"],
        tokenme_api_key=env.get("TOKENME_API_KEY", "").strip(),
        **overrides,
    )  # type: ignore[arg-type]

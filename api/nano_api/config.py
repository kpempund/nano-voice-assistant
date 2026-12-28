"""Runtime configuration for nano-api."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ApiSettings:
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "secret"
    livekit_public_url: str = "ws://localhost:7880"
    livekit_http_url: str = "http://127.0.0.1:7880"
    agent_health_url: str = "http://127.0.0.1:8081/"
    asr_ws_url: str = "ws://127.0.0.1:8000/v1/realtime"
    workspace_mcp_url: str = "http://127.0.0.1:8001/mcp"
    mcp_config_path: str = str(REPO_ROOT / "agent" / "config" / "mcp_servers.yaml")
    sessions_dir: str = str(REPO_ROOT / "data" / "sessions")
    db_path: str = str(REPO_ROOT / "data" / "nano.db")
    google_creds_dir: str = str(Path.home() / ".google_workspace_mcp" / "credentials")
    host_stats_url: str = ""  # services/host-stats; empty: read this machine's own /proc
    web_origin: str = "http://localhost:5173"
    paxa_api_key: str = field(default="", repr=False)  # for voice samples
    wayu_url: str = "http://127.0.0.1:8002"


def load_api_settings(env: Mapping[str, str] | None = None) -> ApiSettings:
    """Build ApiSettings from environment variables (defaults apply when unset or empty)."""
    source = os.environ if env is None else env
    overrides: dict[str, str] = {}
    for f in fields(ApiSettings):
        val = source.get(f.name.upper())
        if val:
            overrides[f.name] = val
    # Global env uses NANO_DB_PATH for db_path.
    if nano_db := source.get("NANO_DB_PATH"):
        overrides["db_path"] = nano_db
    return ApiSettings(**overrides)

"""Connection status and management endpoints (Google, MCP)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, Request

from nano_api.config import ApiSettings
from nano_api.google import GoogleConnection
from nano_api.mcp_status import load_servers, server_status

router = APIRouter()

DISCONNECT_NOTE = "Open sessions may keep working until workspace-mcp restarts."


def _google(request: Request) -> GoogleConnection:
    return request.app.state.google_connection


@router.get("/connections/google")
async def get_google_connection(request: Request, refresh: bool = False) -> dict[str, Any]:
    status = await _google(request).status(refresh=refresh)
    return status.to_dict()


@router.delete("/connections/google")
def delete_google_connection(request: Request) -> dict[str, Any]:
    status = _google(request).disconnect()
    return {**status.to_dict(), "note": DISCONNECT_NOTE}


@router.get("/connections/mcp")
async def get_mcp_connections(request: Request) -> dict[str, Any]:
    settings: ApiSettings = request.app.state.settings
    env = {
        **os.environ,
        **({"WORKSPACE_MCP_URL": settings.workspace_mcp_url} if settings.workspace_mcp_url else {}),
    }
    try:
        servers = load_servers(Path(settings.mcp_config_path), env)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError) as exc:
        return {"servers": [], "error": f"cannot load MCP config: {exc}"}
    statuses = await asyncio.gather(*(server_status(srv) for srv in servers))
    return {"servers": list(statuses)}

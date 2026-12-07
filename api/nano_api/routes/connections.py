"""Connection status and management endpoints (Google, MCP)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from nano_api.google import GoogleConnection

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

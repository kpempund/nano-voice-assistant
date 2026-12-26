"""Data for the main screen's side panels."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from nano_api.upcoming import upcoming_events

router = APIRouter()


@router.get("/system")
async def get_system(request: Request) -> dict[str, Any]:
    return await request.app.state.system_monitor.read()


@router.get("/calendar/upcoming")
async def get_upcoming(request: Request) -> dict[str, Any]:
    state = request.app.state
    return await upcoming_events(
        state.settings.workspace_mcp_url, state.google_connection.current_email()
    )

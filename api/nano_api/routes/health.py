"""Aggregated health endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from nano_api.config import ApiSettings
from nano_api.google import GoogleConnection
from nano_api.health import Check, check_agent, check_asr, check_livekit, gather_health

router = APIRouter()


@router.get("/health")
async def get_health(request: Request) -> dict[str, Any]:
    override: dict[str, Check] | None = getattr(request.app.state, "health_checks", None)
    if override is not None:
        checks = override
    else:
        settings: ApiSettings = request.app.state.settings
        google: GoogleConnection = request.app.state.google_connection

        async def _check_google() -> tuple[bool, str]:
            st = await google.status(timeout_s=1.8)
            return st.connected, st.detail

        checks = {
            "livekit": lambda: check_livekit(settings.livekit_http_url),
            "agent": lambda: check_agent(settings.agent_health_url),
            "asr": lambda: check_asr(settings.asr_ws_url),
            "google": _check_google,
        }
    return await gather_health(checks, timeout_s=2.0)

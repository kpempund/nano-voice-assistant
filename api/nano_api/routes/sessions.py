"""Session history endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from nano_api.sessions import UnreadableSession, list_sessions, read_session

router = APIRouter()


@router.get("/sessions")
def get_sessions(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, list[dict[str, Any]]]:
    root = Path(request.app.state.settings.sessions_dir)
    return {"sessions": list_sessions(root, limit=limit)}


@router.get("/sessions/{session_id}")
def get_session_detail(session_id: str, request: Request) -> dict[str, Any]:
    root = Path(request.app.state.settings.sessions_dir)
    try:
        return read_session(root, session_id)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail="session not found") from e
    except UnreadableSession as e:
        raise HTTPException(status_code=409, detail="unreadable session") from e

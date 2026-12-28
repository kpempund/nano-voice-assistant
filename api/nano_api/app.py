"""FastAPI application factory for nano-api."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from nano_api.config import ApiSettings, load_api_settings
from nano_api.google import GoogleConnection
from nano_api.routes import connections as connections_routes
from nano_api.routes import health as health_routes
from nano_api.routes import panels as panels_routes
from nano_api.routes import sessions as sessions_routes
from nano_api.routes import settings as settings_routes
from nano_api.routes import token as token_routes
from nano_api.routes import tts as tts_routes
from nano_api.settings_store import SettingsStore
from nano_api.system import SystemMonitor


# Not a setting: existing .env files already set WEB_ORIGIN, and the app needs both.
DESKTOP_ORIGIN = "http://tauri.localhost"


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved = settings or load_api_settings()
    app = FastAPI(title="Nano API", version="0.1.0")
    app.state.settings = resolved
    app.state.settings_store = SettingsStore(resolved.db_path)
    app.state.preview_transport = None  # tests stand in for the voice engines here
    app.state.google_connection = GoogleConnection(
        mcp_url=resolved.workspace_mcp_url,
        creds_dir=Path(resolved.google_creds_dir),
    )
    app.state.system_monitor = SystemMonitor(host_stats_url=resolved.host_stats_url)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[resolved.web_origin, DESKTOP_ORIGIN],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    def healthz() -> dict[str, bool]:
        return {"ok": True}

    app.include_router(token_routes.router)
    app.include_router(settings_routes.router)
    app.include_router(sessions_routes.router)
    app.include_router(connections_routes.router)
    app.include_router(health_routes.router)
    app.include_router(panels_routes.router)
    app.include_router(tts_routes.router)

    return app


app = create_app()

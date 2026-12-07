import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from nano_api.app import create_app
from nano_api.config import ApiSettings


@pytest.fixture
def settings(tmp_path: Path) -> ApiSettings:
    return ApiSettings(
        sessions_dir=str(tmp_path / "sessions"),
        db_path=str(tmp_path / "nano.db"),
        google_creds_dir=str(tmp_path / "creds"),
    )


@pytest.fixture
def client(settings: ApiSettings) -> TestClient:
    return TestClient(create_app(settings))


@pytest.fixture
def serve_app():
    """Factory: serve_app(build_app) starts the ASGI app on a free local port, returns its /mcp URL."""
    started: list[tuple[uvicorn.Server, threading.Thread]] = []

    def start(build_app) -> str:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(build_app(), host="127.0.0.1", port=port, log_level="warning")
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        started.append((server, thread))
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline, "fake server did not start"
            time.sleep(0.02)
        return f"http://127.0.0.1:{port}/mcp"

    try:
        yield start
    finally:
        for server, thread in started:
            server.should_exit = True
            thread.join(timeout=5)

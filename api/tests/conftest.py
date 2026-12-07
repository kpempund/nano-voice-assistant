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


@pytest.fixture
def hanging_server():
    """Listening TCP socket that accepts connections and never responds. Yields its port."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    srv.settimeout(0.1)
    conns: list[socket.socket] = []
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            try:
                conns.append(srv.accept()[0])
            except OSError:
                continue

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    try:
        yield srv.getsockname()[1]
    finally:
        stop.set()
        t.join(timeout=2)
        for c in conns:
            c.close()
        srv.close()

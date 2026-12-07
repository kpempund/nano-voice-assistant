from pathlib import Path

import pytest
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

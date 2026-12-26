from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from argon2 import PasswordHasher

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_PASSWORD = "test-access-password"
TEST_PASSWORD_HASH = PasswordHasher().hash(TEST_PASSWORD)
API_KEY = "k" * 40
SESSION_SECRET = "s" * 40


@pytest.fixture(autouse=True)
def fresh_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("API_KEY", API_KEY)
    monkeypatch.setenv("SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("APP_ACCESS_PASSWORD_HASH", TEST_PASSWORD_HASH)
    monkeypatch.setenv("DISABLE_SCHEDULER", "1")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    for key in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL_TO"):
        monkeypatch.delenv(key, raising=False)
    from app.db import init_db

    init_db()
    yield


@pytest.fixture
def db_conn(fresh_env):
    from app.db import get_db

    with get_db() as conn:
        yield conn


@pytest.fixture
def anon_client(fresh_env):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, base_url="https://testserver") as client:
        yield client


@pytest.fixture
def client(anon_client):
    resp = anon_client.post("/api/v1/auth/login", json={"password": TEST_PASSWORD})
    assert resp.status_code == 200, resp.text
    return anon_client

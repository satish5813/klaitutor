import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/tutor_test")
os.environ["ENV"] = "test"
os.environ["AI_MODE"] = os.environ.get("TEST_AI_MODE", "off")
os.environ["CELERY_EAGER"] = "true"
os.environ["STORAGE_DIR"] = os.environ.get("TEST_STORAGE_DIR", "var/test-objects")

import pytest
from pydantic import SecretStr
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import security
from app.config import settings as _settings
from app.db import Base, SessionLocal, engine
from app.main import app

assert "tutor_test" in str(engine.url) or os.environ.get("ALLOW_NON_TEST_DB") == "1", "tests must use a test database"


_settings.build_media = False  # pictures and videos use the local image model and Chrome: the media tests switch it on with a fake maker
_settings.jobs_in_background = False  # tests read job results right after the request that started them


@pytest.fixture(scope="session", autouse=True)
def _migrate():
    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")


@pytest.fixture(scope="session", autouse=True)
def _runner():
    """A real runner process (apps/runner) on a free port, as in development. Learner SQL never runs in the API."""
    import socket
    import subprocess
    import sys
    import time

    import httpx

    from app import runner
    from app.config import settings
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    path = os.path.join(os.path.dirname(__file__), "..", "..", "runner", "runner.py")
    proc = subprocess.Popen([sys.executable, path, "--port", str(port)], env={"RUNNER_TOKEN": "test-runner-token", "PATH": os.environ.get("PATH", "")},
                            stdout=subprocess.DEVNULL)
    settings.code_runner_url, settings.runner_token = f"http://127.0.0.1:{port}", SecretStr("test-runner-token")
    for _ in range(100):
        try:
            httpx.get(f"{settings.code_runner_url}/health", timeout=0.2)
            break
        except httpx.HTTPError:
            time.sleep(0.05)
    runner._health.update(at=0.0, value=None)
    yield f"http://127.0.0.1:{port}"
    proc.terminate()


@pytest.fixture(autouse=True)
def _clean():
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    security._failures.clear()
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def client():
    return TestClient(app)


def login(client: TestClient, email: str, password: str = "demo-pass-123") -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    client.headers["x-csrf-token"] = r.json()["csrf_token"]
    return r.json()


def as_user(email: str, password: str = "demo-pass-123") -> TestClient:
    c = TestClient(app)
    login(c, email, password)
    return c

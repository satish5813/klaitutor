import logging

from sqlalchemy import create_engine

from app import db as dbmod
from app.logging_setup import redact


def test_live_and_ready(client):
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"
    assert r.headers["x-request-id"]


def test_db_failure_affects_readiness_and_recovers(client, monkeypatch):
    good = dbmod.engine
    monkeypatch.setattr(dbmod, "engine", create_engine("postgresql+psycopg://localhost:1/nope",
                                                       connect_args={"connect_timeout": 1}))
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 503 and r.json()["checks"]["database"] == "unavailable"
    assert client.get("/api/v1/health/live").status_code == 200  # liveness unaffected
    monkeypatch.setattr(dbmod, "engine", good)
    assert client.get("/api/v1/health/ready").status_code == 200


def test_request_id_echoed_and_structured_errors(client):
    r = client.get("/api/v1/me", headers={"x-request-id": "abc123"})
    assert r.status_code == 401
    assert r.headers["x-request-id"] == "abc123"
    assert r.json()["error"] == {"code": "not_signed_in", "message": "Please sign in", "request_id": "abc123"}


def test_validation_errors_are_structured(client):
    r = client.post("/api/v1/auth/login", json={"email": "not-an-email"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"


def test_payload_limit(client):
    r = client.post("/api/v1/auth/login", content=b"x" * (600 * 1024), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_log_redaction():
    assert "hunter2" not in redact("login password=hunter2 for a@b.com")
    assert "[EMAIL]" in redact("user a@b.com")
    assert "AIza" not in redact("key AIzaSyA1234567890abcdefghijk")
    logging.getLogger("x").info("token=%s", "abc")


def test_no_ai_by_default():
    from app.config import settings

    assert settings.ai_mode == "off"

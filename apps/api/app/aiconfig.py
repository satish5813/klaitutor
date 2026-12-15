"""Per-institution AI settings: mode, provider keys and model ids. Entered on the Settings screen (admin) or, as the
fallback, in the server environment. Keys are encrypted with a server key (SETTINGS_KEY, else var/settings.key created
with owner-only permissions) so a database copy alone does not expose them. Keys are never returned by the API."""
import os
from dataclasses import dataclass
from pathlib import Path

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AiSetting

KEY_FILE = Path("var/settings.key")


def _fernet() -> Fernet:
    k = os.environ.get("SETTINGS_KEY", "").encode()
    if not k:
        if not KEY_FILE.exists():
            KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(Fernet.generate_key())
        k = KEY_FILE.read_bytes().strip()
    return Fernet(k)


def seal(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def _open(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None  # server key changed: the saved key must be entered again


@dataclass
class AiConfig:
    mode: str
    gemini_key: str | None
    gemini_model: str | None
    openai_key: str | None
    openai_model: str | None
    from_screen: bool


def _env(v) -> str | None:
    return v.get_secret_value() if hasattr(v, "get_secret_value") else v or None


def get(db: Session | None, tenant_id) -> AiConfig:
    """Settings saved on screen win; otherwise the server environment."""
    row = db.scalar(select(AiSetting).where(AiSetting.tenant_id == tenant_id)) if db is not None and tenant_id else None
    env = (_env(settings.gemini_api_key), _env(settings.openai_api_key))
    if row is None:
        return AiConfig(settings.ai_mode, env[0], settings.gemini_model, env[1], settings.openai_model, False)
    return AiConfig(row.mode, _open(row.gemini_key) or env[0], row.gemini_model or settings.gemini_model,
                    _open(row.openai_key) or env[1], row.openai_model or settings.openai_model, True)


def public(db: Session, tenant_id) -> dict:
    row = db.scalar(select(AiSetting).where(AiSetting.tenant_id == tenant_id))
    c = get(db, tenant_id)
    hint = (row.hints if row else {}) or {}
    return {"mode": c.mode, "saved_on_screen": c.from_screen,
            "gemini": {"model": c.gemini_model, "key_set": bool(c.gemini_key), "key_hint": hint.get("gemini"),
                       "key_from": "screen" if row and row.gemini_key and _open(row.gemini_key) else "server file" if settings.gemini_api_key else None},
            "openai": {"model": c.openai_model, "key_set": bool(c.openai_key), "key_hint": hint.get("openai"),
                       "key_from": "screen" if row and row.openai_key and _open(row.openai_key) else "server file" if settings.openai_api_key else None},
            "last_test": (row.last_test if row else {}) or {}}


def test(c: AiConfig, provider: str) -> dict:
    """Checks the key and model by reading the model's description: no tokens are generated, so nothing is billed."""
    key, model = (c.gemini_key, c.gemini_model) if provider == "gemini" else (c.openai_key, c.openai_model)
    if not key or not model:
        return {"ok": False, "message": "Enter a key and a model first"}
    try:
        if provider == "gemini":
            r = httpx.get(f"https://generativelanguage.googleapis.com/v1beta/models/{model}", headers={"x-goog-api-key": key}, timeout=10)
        else:
            r = httpx.get(f"https://api.openai.com/v1/models/{model}", headers={"authorization": f"Bearer {key}"}, timeout=10)
    except httpx.HTTPError as e:
        return {"ok": False, "message": f"Could not reach {provider} ({type(e).__name__})"}
    if r.status_code == 200:
        return {"ok": True, "message": f"Key accepted; model {model} is available"}
    reason = {400: "the key or model id is not valid", 401: "the key was refused", 403: "the key was refused", 404: f"model {model} was not found"}
    return {"ok": False, "message": f"{provider}: {reason.get(r.status_code, f'error {r.status_code}')}"}

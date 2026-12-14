"""Opt-in server transcription adapter with measured speech seconds. Off unless TRANSCRIPTION_PROVIDER is set.

`fixture` is a deterministic local stand-in for tests and demos: it reads the uploaded bytes as UTF-8 text and is
labelled as such; it is never shown as a connected provider. No paid provider is implemented in this build, so any other
value is reported as unavailable rather than pretending to work."""
import uuid

from sqlalchemy.orm import Session

from app.config import settings
from app.models import ModelUsage

MAX_CLIP_S = 300


class Unavailable(Exception):
    pass


def status() -> dict:
    p = settings.transcription_provider
    if not p:
        return {"available": False, "provider": None, "reason": "Server transcription is turned off."}
    if p == "fixture":
        return {"available": True, "provider": "fixture", "reason": "Local test transcription (not a real speech service)."}
    return {"available": False, "provider": p, "reason": f"Transcription provider '{p}' is not available in this build."}


def transcribe(db: Session, tenant_id, audio: bytes, seconds: int, language: str, user_id=None) -> dict:
    st = status()
    if not st["available"]:
        raise Unavailable(st["reason"])
    seconds = max(1, min(int(seconds), MAX_CLIP_S))
    text = audio.decode("utf-8", "ignore").strip()
    confidence = 0.4 if text.startswith("~") else 0.92  # fixture convention: a leading ~ simulates an unclear recording
    db.add(ModelUsage(tenant_id=tenant_id, provider="fixture", model="fixture", provider_request_id=f"stt-{uuid.uuid4()}", template="transcribe",
                      template_version="v1", purpose="viva:transcribe", speech_seconds=seconds, user_id=user_id))
    return {"text": text.lstrip("~ "), "confidence": confidence, "seconds": seconds, "provider": "fixture"}

"""Proctoring adapter (step 23). No institutional proctoring API was available to inspect (see docs/proctoring-adapter.md),
so this module defines the contract an existing service must meet and ships a labelled fixture for tests and demos.

Per-assessment settings live in blueprint.settings["proctoring"]:
  mode: off | events | av        (practice and uncontrolled sets are always off)
  camera, microphone: bool       (av only)
  screen: bool                   (av only; the learner shares the entire screen, checked in the browser)
  fullscreen: bool               (questions are hidden while the exam is not full screen; leaving is recorded, never penalised)
Topic exams (ladder-v1) use the same settings from course.settings["topic_exam_proctoring"]; the prerequisite check is never proctored.
  alternative: events | contact  (what a learner who declines or lacks devices gets)
Capture happens only inside an open controlled exam session. Events are minimal and named; nothing here infers
sentiment, honesty or marks, and nothing changes a score."""
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Attempt, Incident, ProctorEvent

MODES = ("off", "events", "av")
EVENT_KINDS = ("notice_accepted", "devices_granted", "devices_denied", "alternative_used", "access_requested", "provider_started",
               "provider_unavailable", "provider_stopped", "provider_stop_failed", "camera_started", "camera_stopped", "track_ended",
               "tab_hidden", "tab_visible", "fullscreen_exit", "disconnect", "fullscreen_entered", "screen_started", "screen_stopped",
               "screen_not_entire")
CLIENT_KINDS = ("camera_started", "camera_stopped", "track_ended", "fullscreen_exit", "disconnect", "fullscreen_entered", "screen_started",
                "screen_stopped", "screen_not_entire", "tab_hidden", "tab_visible")
DEFAULT = {"mode": "off", "camera": False, "microphone": False, "screen": False, "fullscreen": False, "alternative": "events"}


class Unavailable(Exception):
    pass


def config(bp) -> dict:
    c = DEFAULT | ((bp.settings or {}).get("proctoring") or {})
    return c if bp.controlled else dict(DEFAULT)  # informal practice is always off


def topic_config(course) -> dict:
    return DEFAULT | ((course.settings or {}).get("topic_exam_proctoring") or {})


def validate(controlled: bool, c: dict) -> dict:
    c = DEFAULT | {k: v for k, v in c.items() if k in DEFAULT}
    if c["mode"] not in MODES or c["alternative"] not in ("events", "contact"):
        raise ValueError("unknown proctoring mode or alternative")
    if not controlled and c["mode"] != "off":
        raise ValueError("practice and uncontrolled sets cannot be proctored")
    if c["mode"] == "off":
        c["fullscreen"] = False
    if c["mode"] != "av":
        c["camera"] = c["microphone"] = c["screen"] = False
    elif not (c["camera"] or c["microphone"] or c["screen"]):
        raise ValueError("audio/video proctoring needs a camera, a microphone or screen sharing")
    return c


_health: dict = {"at": 0.0, "value": None}


def status(fresh: bool = False) -> dict:
    """{available, provider, reason}. Unconfigured or unreachable means unavailable: an exam is then never reported as protected."""
    p = settings.proctor_provider
    if not p:
        return {"available": False, "provider": None, "reason": "No proctoring service is configured."}
    if p == "fixture":
        return {"available": True, "provider": "fixture", "reason": "Local test adapter: nothing leaves this device and no one watches the feed."}
    if p != "http" or not settings.proctor_api_url:
        return {"available": False, "provider": p, "reason": f"Proctoring provider '{p}' is not supported or has no address."}
    if not fresh and time.monotonic() - _health["at"] < 30 and _health["value"]:
        return _health["value"]
    try:
        h = httpx.get(f"{settings.proctor_api_url}/health", headers=_auth(), timeout=3).json()
        ok = h.get("ok") is True and h.get("contract") == "proctor-v1"
        out = {"available": ok, "provider": "http", "reason": None if ok else "The proctoring service does not speak contract proctor-v1."}
    except (httpx.HTTPError, ValueError):
        out = {"available": False, "provider": "http", "reason": "The proctoring service is not reachable."}
    _health.update(at=time.monotonic(), value=out)
    return out


def _auth() -> dict:
    return {"authorization": f"Bearer {settings.proctor_token.get_secret_value()}"} if settings.proctor_token else {}


def start(attempt_id, c: dict) -> dict:
    """Open a provider session for this exam attempt. Returns {ref, client}; raises Unavailable."""
    st = status()
    if not st["available"]:
        raise Unavailable(st["reason"])
    if st["provider"] == "fixture":
        return {"ref": f"fixture-{attempt_id}", "client": {"kind": "local_preview", "upload": False}}
    try:
        r = httpx.post(f"{settings.proctor_api_url}/sessions", headers=_auth(), timeout=5,
                       json={"external_ref": str(attempt_id), "camera": c["camera"], "microphone": c["microphone"],
                                 "screen": c.get("screen", False)})
        r.raise_for_status()
        body = r.json()
        return {"ref": str(body["ref"]), "client": body.get("client") or {}}
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise Unavailable("The proctoring service did not start a session.") from e


def stop(ref: str) -> bool:
    if ref.startswith("fixture-"):
        return True
    try:
        httpx.post(f"{settings.proctor_api_url}/sessions/{ref}/stop", headers=_auth(), timeout=5).raise_for_status()
        return True
    except httpx.HTTPError:
        return False


def record(db: Session, a: Attempt | None, user_id, blueprint_id, kind: str, **detail) -> None:
    assert kind in EVENT_KINDS, kind
    now = datetime.now(UTC)
    db.add(ProctorEvent(tenant_id=a.tenant_id if a else detail.pop("tenant_id"), attempt_id=a.id if a else None, user_id=user_id,
                        blueprint_id=blueprint_id, kind=kind, detail=detail, at=now,
                        expires_at=now + timedelta(days=settings.proctor_event_retention_days)))


def begin(db: Session, a: Attempt, pc: dict, alternative: bool) -> dict:
    """Capture starts only here, inside an open exam attempt. 'protected' is true only when a provider session really started."""
    pr = pc | {"protected": False, "capturing": False, "status": "events_only" if pc["mode"] == "events" else None, "reason": None}
    record(db, a, a.user_id, a.blueprint_id, "notice_accepted", mode=pc["mode"])
    if pc["mode"] != "av":
        return pr
    if alternative:
        record(db, a, a.user_id, a.blueprint_id, "alternative_used", alternative="events")
        return pr | {"status": "alternative", "alternative": "events", "camera": False, "microphone": False, "screen": False}
    record(db, a, a.user_id, a.blueprint_id, "devices_granted")
    try:
        s = start(a.id, pc)
    except Unavailable as e:
        record(db, a, a.user_id, a.blueprint_id, "provider_unavailable")
        return pr | {"status": "unavailable", "reason": str(e)}
    record(db, a, a.user_id, a.blueprint_id, "provider_started")
    return pr | {"status": "active", "protected": True, "capturing": True, "ref": s["ref"], "client": s["client"]}


def end(db: Session, a: Attempt, reason: str) -> None:
    """Called on submit, expiry or failure: stop the provider session; the browser stops its own tracks."""
    pr = (a.state or {}).get("proctor") or {}
    if pr.get("ref") and not pr.get("stopped"):
        ok = stop(pr["ref"])
        record(db, a, a.user_id, a.blueprint_id, "provider_stopped" if ok else "provider_stop_failed", reason=reason)
        pr["stopped"] = True


def purge(db: Session, now: datetime | None = None) -> dict:
    """Retention: drop expired events unless an incident that is not closed holds the attempt; drop expired closed incidents."""
    now = now or datetime.now(UTC)
    held = select(Incident.attempt_id).where(Incident.status != "closed", Incident.status != "no_issue")
    ev = db.execute(delete(ProctorEvent).where(ProctorEvent.expires_at < now, (ProctorEvent.attempt_id.is_(None)) | ProctorEvent.attempt_id.not_in(held)))
    inc = db.execute(delete(Incident).where(Incident.expires_at.is_not(None), Incident.expires_at < now, Incident.status.in_(("closed", "no_issue"))))
    db.commit()
    return {"events": ev.rowcount, "incidents": inc.rowcount}


def close_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(days=settings.proctor_incident_retention_days)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["purge"]:
        from app.db import SessionLocal

        print(purge(SessionLocal()))
    else:
        assert validate(True, {"mode": "av", "camera": True})["camera"]
        for bad in ((False, {"mode": "events"}), (True, {"mode": "av"}), (True, {"mode": "watch"})):
            try:
                validate(*bad)
                raise AssertionError(bad)
            except ValueError:
                pass
        assert validate(True, {"mode": "events", "camera": True})["camera"] is False
        assert validate(True, {"mode": "av", "screen": True, "fullscreen": True}) | {} == DEFAULT | {"mode": "av", "screen": True, "fullscreen": True}
        assert validate(True, {"mode": "off", "fullscreen": True})["fullscreen"] is False
        print("proctor settings ok")

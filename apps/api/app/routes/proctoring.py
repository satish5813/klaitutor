"""Step 23: proctoring settings, incident review, appeals. People decide; events never change marks."""
import uuid
from collections import Counter
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import proctor
from app.config import settings
from app.db import get_db
from app.errors import ApiError, forbidden, not_found
from app.models import Attempt, Blueprint, Course, CourseVersion, Incident, KnowledgeNode, Offering, ProctorEvent, User
from app.security import Principal, audit, current_principal, require

router = APIRouter(tags=["proctoring"])


class ConfigIn(BaseModel):
    mode: str = Field(pattern="^(off|events|av)$")
    camera: bool = False
    microphone: bool = False
    alternative: str = Field("events", pattern="^(events|contact)$")


class TopicConfigIn(ConfigIn):
    screen: bool = False
    fullscreen: bool = False


class OpenIn(BaseModel):
    attempt_id: uuid.UUID
    summary: str = Field(min_length=5, max_length=2000)


class DecideIn(BaseModel):
    status: str = Field(pattern="^(no_issue|follow_up)$")
    note: str = Field(min_length=3, max_length=2000)


class AppealIn(BaseModel):
    text: str = Field(min_length=5, max_length=3000)


class AppealDecisionIn(BaseModel):
    decision: str = Field(pattern="^(upheld|overturned)$")
    note: str = Field(min_length=3, max_length=2000)


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- admin settings
@router.get("/admin/proctoring")
def overview(db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator", "auditor"))):
    tests = []
    rows = db.execute(select(Blueprint, CourseVersion).join(CourseVersion, CourseVersion.id == Blueprint.version_id)
                      .where(Blueprint.tenant_id == p.tenant_id, Blueprint.controlled.is_(True)).order_by(Blueprint.title))
    for bp, v in rows:
        tests.append({"id": str(bp.id), "title": bp.title, "kind": bp.kind, "version": v.label or str(v.id)[:8],
                      "version_status": v.status, "proctoring": proctor.config(bp)})
    topic = [{"id": str(c.id), "code": c.code, "title": c.title, "proctoring": proctor.topic_config(c)}
             for c in db.scalars(select(Course).where(Course.tenant_id == p.tenant_id).order_by(Course.code))]
    return {"provider": proctor.status(fresh=True), "tests": tests, "topic_exams": topic,
            "retention": {"event_days": settings.proctor_event_retention_days, "incident_days": settings.proctor_incident_retention_days},
            "practice": "Practice, lessons and uncontrolled sets are never proctored."}


@router.put("/admin/proctoring/tests/{blueprint_id}")
def configure(blueprint_id: uuid.UUID, body: ConfigIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    bp = db.get(Blueprint, blueprint_id)
    if bp is None or bp.tenant_id != p.tenant_id:
        raise not_found("test")
    try:
        c = proctor.validate(bp.controlled, body.model_dump())
    except ValueError as e:
        raise ApiError(422, "invalid_proctoring", str(e)[0].upper() + str(e)[1:])
    before = proctor.config(bp)
    bp.settings = {**(bp.settings or {}), "proctoring": c}
    audit(db, request, p, "proctoring.configure", "blueprint", bp.id, before=before, after=c)
    db.commit()
    return {"id": str(bp.id), "proctoring": c, "provider": proctor.status()}


@router.put("/admin/proctoring/courses/{course_id}")
def configure_topic(course_id: uuid.UUID, body: TopicConfigIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    """Proctoring for a course's topic exams (the prerequisite check is never proctored)."""
    c = db.get(Course, course_id)
    if c is None or c.tenant_id != p.tenant_id:
        raise not_found("course")
    try:
        cfg = proctor.validate(True, body.model_dump())
    except ValueError as e:
        raise ApiError(422, "invalid_proctoring", str(e)[0].upper() + str(e)[1:])
    before = proctor.topic_config(c)
    c.settings = {**(c.settings or {}), "topic_exam_proctoring": cfg}
    audit(db, request, p, "proctoring.configure_topic_exam", "course", c.id, before=before, after=cfg)
    db.commit()
    return {"id": str(c.id), "proctoring": cfg, "provider": proctor.status()}


def _title(db: Session, a: Attempt) -> str:
    if a.blueprint_id:
        return db.get(Blueprint, a.blueprint_id).title
    name = db.scalar(select(KnowledgeNode.name).where(KnowledgeNode.version_id == a.version_id, KnowledgeNode.external_id == a.target_node))
    return f"Topic exam: {name or a.target_node}"


# ---------------------------------------------------------------- faculty review
def _offering(db: Session, p: Principal, oid, *roles) -> Offering:
    off = db.get(Offering, oid)
    if off is None or off.tenant_id != p.tenant_id or not p.staff_for_offering(off, *(roles or ("faculty", "coordinator", "admin", "auditor"))):
        raise not_found("offering")
    return off


def _incident(i: Incident, staff: bool) -> dict:
    d = {"id": str(i.id), "attempt_id": str(i.attempt_id), "status": i.status, "summary": i.summary, "decision_note": i.decision_note,
         "appeal": i.appeal, "created_at": i.created_at.isoformat(), "updated_at": i.updated_at.isoformat(),
         "expires_at": i.expires_at.isoformat() if i.expires_at else None}
    if staff:
        d["history"] = i.history
    return d


@router.get("/faculty/incidents")
def queue(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off = _offering(db, p, offering_id)
    attempts = []
    q = select(Attempt).where(Attempt.offering_id == off.id, Attempt.kind.in_(("exam", "ladder"))).order_by(Attempt.started_at.desc())
    for a in db.scalars(q):
        pr = (a.state or {}).get("proctor")
        if not pr:
            continue
        counts = Counter(db.scalars(select(ProctorEvent.kind).where(ProctorEvent.attempt_id == a.id)))
        attempts.append({"attempt_id": str(a.id), "learner": db.get(User, a.user_id).display_name, "test": _title(db, a),
                         "status": a.status, "mode": pr.get("mode"), "protected": pr.get("protected"), "proctor_status": pr.get("status"),
                         "events": dict(counts), "started_at": a.started_at.isoformat()})
    requests = [{"learner": db.get(User, e.user_id).display_name, "test": db.get(Blueprint, e.blueprint_id).title, "at": e.at.isoformat(),
                 "devices": e.detail.get("devices")}
                for e in db.scalars(select(ProctorEvent).join(Blueprint, Blueprint.id == ProctorEvent.blueprint_id)
                                    .where(ProctorEvent.kind == "access_requested", Blueprint.version_id.in_(
                                        select(CourseVersion.id).where(CourseVersion.course_id == off.course_id)), ProctorEvent.tenant_id == p.tenant_id))]
    requests += [{"learner": db.get(User, e.user_id).display_name, "test": f"Topic exam: {e.detail.get('topic')}", "at": e.at.isoformat(),
                  "devices": e.detail.get("devices")}
                 for e in db.scalars(select(ProctorEvent).where(
                     ProctorEvent.kind == "access_requested", ProctorEvent.blueprint_id.is_(None), ProctorEvent.tenant_id == p.tenant_id,
                     ProctorEvent.detail["offering_id"].astext == str(off.id)))]
    incidents = db.scalars(select(Incident).where(Incident.offering_id == off.id).order_by(Incident.created_at.desc()))
    return {"attempts": attempts, "access_requests": requests, "incidents": [_incident(i, True) for i in incidents],
            "note": "Events are facts about the session (for example the tab was hidden). They are not evidence of misconduct by themselves."}


def _attempt(db: Session, p: Principal, aid, *roles) -> Attempt:
    a = db.get(Attempt, aid)
    if a is None or a.tenant_id != p.tenant_id or a.kind not in ("exam", "ladder") or not (a.state or {}).get("proctor"):
        raise not_found("attempt")
    _offering(db, p, a.offering_id, *roles)
    return a


@router.get("/faculty/incidents/attempts/{attempt_id}")
def events(attempt_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _attempt(db, p, attempt_id)
    audit(db, request, p, "evidence.access", "proctor_events", a.id)
    db.commit()
    evs = db.scalars(select(ProctorEvent).where(ProctorEvent.attempt_id == a.id).order_by(ProctorEvent.at))
    return {"attempt_id": str(a.id), "learner": db.get(User, a.user_id).display_name, "proctoring": {k: v for k, v in a.state["proctor"].items()
                                                                                                    if k not in ("ref", "client")},
            "events": [{"kind": e.kind, "at": e.at.isoformat(), "detail": e.detail, "expires_at": e.expires_at.isoformat()} for e in evs]}


@router.post("/faculty/incidents")
def open_incident(body: OpenIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _attempt(db, p, body.attempt_id, "faculty", "coordinator", "admin")
    if db.scalar(select(Incident.id).where(Incident.attempt_id == a.id, Incident.status.in_(("open", "follow_up", "appealed")))):
        raise ApiError(409, "incident_exists", "This attempt already has an open incident")
    now = _now()
    i = Incident(tenant_id=a.tenant_id, attempt_id=a.id, user_id=a.user_id, offering_id=a.offering_id, summary=body.summary, opened_by=p.id,
                 history=[{"at": now.isoformat(), "by": str(p.id), "action": "opened"}], created_at=now, updated_at=now)
    db.add(i)
    db.flush()
    audit(db, request, p, "incident.open", "incident", i.id, attempt=str(a.id))
    db.commit()
    return _incident(i, True)


def _staff_incident(db: Session, p: Principal, iid, *roles) -> Incident:
    i = db.get(Incident, iid, with_for_update=True)
    if i is None or i.tenant_id != p.tenant_id:
        raise not_found("incident")
    _offering(db, p, i.offering_id, *roles)
    return i


@router.put("/faculty/incidents/{incident_id}")
def decide(incident_id: uuid.UUID, body: DecideIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """A person's decision. It never changes marks; any academic consequence goes through the institution's own process."""
    i = _staff_incident(db, p, incident_id, "faculty", "coordinator", "admin")
    if i.status != "open":
        raise ApiError(409, "already_decided", "This incident already has a decision")
    now = _now()
    i.status, i.decision_note, i.reviewed_by, i.updated_at = body.status, body.note, p.id, now
    i.history = [*i.history, {"at": now.isoformat(), "by": str(p.id), "action": body.status}]
    if body.status == "no_issue":
        i.expires_at = proctor.close_expiry()
    audit(db, request, p, "incident.decide", "incident", i.id, status=body.status)
    db.commit()
    return _incident(i, True)


@router.put("/faculty/incidents/{incident_id}/appeal")
def decide_appeal(incident_id: uuid.UUID, body: AppealDecisionIn, request: Request, db: Session = Depends(get_db),
                  p: Principal = Depends(current_principal)):
    i = _staff_incident(db, p, incident_id, "coordinator", "admin")
    if i.status != "appealed":
        raise ApiError(409, "no_appeal", "There is no appeal waiting on this incident")
    if i.reviewed_by == p.id:
        raise forbidden("Someone other than the original reviewer decides the appeal")
    now = _now()
    i.appeal = {**i.appeal, "decision": body.decision, "note": body.note, "decided_at": now.isoformat()}
    i.status, i.updated_at, i.expires_at = "closed", now, proctor.close_expiry()
    i.history = [*i.history, {"at": now.isoformat(), "by": str(p.id), "action": f"appeal_{body.decision}"}]
    audit(db, request, p, "incident.appeal_decide", "incident", i.id, decision=body.decision)
    db.commit()
    return _incident(i, True)


# ---------------------------------------------------------------- learner
@router.get("/me/incidents")
def mine(db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    rows = db.scalars(select(Incident).where(Incident.user_id == p.id).order_by(Incident.created_at.desc()))
    return [_incident(i, False) | {"test": _title(db, db.get(Attempt, i.attempt_id))} for i in rows]


@router.post("/incidents/{incident_id}/appeal")
def appeal(incident_id: uuid.UUID, body: AppealIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    i = db.get(Incident, incident_id, with_for_update=True)
    if i is None or i.user_id != p.id:
        raise not_found("incident")
    if i.status != "follow_up":
        raise ApiError(409, "not_appealable", "Only a decision that needs follow-up can be appealed")
    now = _now()
    i.status, i.updated_at, i.appeal = "appealed", now, {"text": body.text, "at": now.isoformat()}
    i.history = [*i.history, {"at": now.isoformat(), "by": str(p.id), "action": "appealed"}]
    audit(db, request, p, "incident.appeal", "incident", i.id)
    db.commit()
    return _incident(i, False)

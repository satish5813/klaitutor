"""Step 14: review queue, decisions, publish and rollback."""
import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import release
from app.db import get_db
from app.errors import ApiError, forbidden, not_found
from app.models import Asset, AuditLog, Course, CourseVersion, Item, Offering
from app.routes.courses import can_write, load_version
from app.security import Principal, audit, require_staff

router = APIRouter(tags=["review"])
REVIEWERS = ("admin", "coordinator", "faculty")


@router.get("/versions/{version_id}/release-check")
def check(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    return release.release_check(db, load_version(db, p, version_id))


@router.get("/versions/{version_id}/review-queue")
def review_queue(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    return release.queue(db, load_version(db, p, version_id))


def _target(db: Session, p: Principal, target_type: str, target_id: uuid.UUID):
    model = {"asset": Asset, "item": Item}.get(target_type)
    obj = db.get(model, target_id) if model else None
    if not obj or obj.tenant_id != p.tenant_id:
        raise not_found("review target")
    return obj


@router.get("/review/{target_type}/{target_id}")
def review_detail(target_type: str, target_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    return release.detail(db, target_type, _target(db, p, target_type, target_id))


class Decision(BaseModel):
    decision: str = Field(pattern="^(accept|reject|changes|comment)$")
    comment: str = Field(default="", max_length=4000)
    revision: int | None = None  # the revision the reviewer looked at


@router.post("/review/{target_type}/{target_id}")
def review_decide(target_type: str, target_id: uuid.UUID, body: Decision, request: Request, db: Session = Depends(get_db),
                  p: Principal = Depends(require_staff)):
    if not p.any_role(*REVIEWERS):
        raise forbidden()
    obj = _target(db, p, target_type, target_id)
    v = load_version(db, p, obj.version_id)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen")
    current = obj.current_no if target_type == "asset" else obj.revision
    if body.revision is not None and body.revision != current:
        raise ApiError(409, "stale_review", f"This changed since you opened it (now revision {current}). Reload before deciding.")
    if body.decision in ("reject", "changes") and not body.comment.strip():
        raise ApiError(422, "comment_required", "Say what must change")
    if body.decision == "accept" and target_type == "asset" and (obj.checks or {}).get("failed"):
        raise ApiError(409, "checks_failing", "Fix the failing code checks before accepting")
    release.decide(db, v, target_type, obj, body.decision, body.comment, p.id)
    audit(db, request, p, f"review.{body.decision}", target_type, obj.id, revision=current)
    db.commit()
    return release.detail(db, target_type, obj)


class BulkIn(BaseModel):
    what: str = Field(pattern="^(material|questions)$")


MATERIAL_KINDS = ("lesson", "mindmap", "slide", "slide_deck")


@router.post("/versions/{version_id}/review/accept-course-page")
def accept_course_page(version_id: uuid.UUID, body: BulkIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """A reviewer accepts, in one action, the drafts taken word for word from the course page (no AI). AI drafts, failing checks and
    incomplete pages are left in the queue. Each acceptance is recorded as a review decision by this reviewer."""
    if not p.any_role(*REVIEWERS):
        raise forbidden()
    v = load_version(db, p, version_id)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen")
    note = "Accepted together with the other course-page drafts: taken from the course page, no AI"
    done, skipped = 0, []
    if body.what == "material":
        rows = db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.origin == "course_page", Asset.kind.in_(MATERIAL_KINDS),
                                              Asset.status.in_(("draft", "needs_review", "stale"))))
        for a in rows:
            why = "code checks failing" if (a.checks or {}).get("failed") else release.incomplete(a)
            if why:
                skipped.append({"ref": a.key, "why": why})
                continue
            release.decide(db, v, "asset", a, "accept", note, p.id)
            done += 1
    else:
        for i in db.scalars(select(Item).where(Item.version_id == v.id, Item.external_id.startswith("CP-"), Item.status == "draft")):
            release.decide(db, v, "item", i, "accept", note, p.id)
            done += 1
    audit(db, request, p, "review.accept_course_page", "course_version", v.id, what=body.what, accepted=done, skipped=len(skipped))
    db.commit()
    return {"accepted": done, "skipped": skipped}


class PublishIn(BaseModel):
    label: str = Field(default="", max_length=200)
    offering_ids: list[uuid.UUID] = []


def _offerings(db: Session, p: Principal, v: CourseVersion, ids: list[uuid.UUID]) -> list[Offering]:
    offs = []
    for oid in ids:
        o = db.get(Offering, oid)
        if not o or o.tenant_id != p.tenant_id or o.course_id != v.course_id:
            raise ApiError(422, "invalid_offering", "Offerings must belong to this course")
        offs.append(o)
    return offs


@router.post("/versions/{version_id}/publish")
def publish(version_id: uuid.UUID, body: PublishIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    if not can_write(p):
        raise forbidden()
    v = load_version(db, p, version_id)
    if v.status != "draft":
        raise ApiError(409, "already_released", "Only a draft can be published")
    rc = release.release_check(db, v)
    if not rc["ready"]:
        raise ApiError(409, "release_blocked", "Resolve the blockers before publishing", {"blockers": rc["blockers"]})
    if body.label:
        v.label = body.label
    out = release.publish(db, v, p.id, _offerings(db, p, v, body.offering_ids))
    audit(db, request, p, "version.publish", "version", v.id, number=v.number, demo=v.is_demo, warnings=len(rc["warnings"]), **out)
    db.commit()
    return {"version_id": str(v.id), "status": v.status, "published_at": v.published_at.isoformat(), "warnings": rc["warnings"], **out}


class RollbackIn(BaseModel):
    to_version_id: uuid.UUID
    offering_ids: list[uuid.UUID] = Field(min_length=1)
    repin: bool = False
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/versions/{version_id}/rollback")
def rollback(version_id: uuid.UUID, body: RollbackIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    if not can_write(p):
        raise forbidden()
    v = load_version(db, p, version_id)
    target = load_version(db, p, body.to_version_id)
    if v.status != "published" or target.status != "published" or target.course_id != v.course_id or target.id == v.id:
        raise ApiError(409, "invalid_rollback", "Roll back from a published release to another published release of the same course")
    out = release.rollback(db, v, target, _offerings(db, p, v, body.offering_ids), body.repin)
    audit(db, request, p, "version.rollback", "version", v.id, to=str(target.id), reason=body.reason, **out)
    db.commit()
    return {"version_id": str(v.id), "status": v.status, "to_version_id": str(target.id), **out}


@router.get("/courses/{course_id}/releases")
def releases(course_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    c = db.get(Course, course_id)
    if not c or c.tenant_id != p.tenant_id:
        raise not_found("course")
    vs = list(db.scalars(select(CourseVersion).where(CourseVersion.course_id == c.id).order_by(CourseVersion.number)))
    ids = [str(v.id) for v in vs]
    log = db.scalars(select(AuditLog).where(AuditLog.target_type == "version", AuditLog.target_id.in_(ids),
                                            AuditLog.action.in_(("version.publish", "version.rollback"))).order_by(AuditLog.created_at))
    offs = list(db.scalars(select(Offering).where(Offering.course_id == c.id)))
    return {"versions": [{"id": str(v.id), "number": v.number, "label": v.label, "status": v.status, "is_demo": v.is_demo,
                          "published_at": v.published_at.isoformat() if v.published_at else None} for v in vs],
            "offerings": [{"id": str(o.id), "title": o.title, "current_version_id": str(o.current_version_id) if o.current_version_id else None} for o in offs],
            "history": [{"action": a.action, "version_id": a.target_id, "detail": a.detail, "at": a.created_at.isoformat()} for a in log]}

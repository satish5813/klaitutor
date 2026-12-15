"""Step 10: curated lessons, catalogues, variation planning, paraphrase dedupe and code verification."""
import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import assets, verify, videos
from app.db import get_db
from app.errors import ApiError, forbidden, not_found
from app.models import Asset, Enrollment, KnowledgeNode, Offering
from app.routes.courses import load_version
from app.routes.generation import load_asset
from app.security import Principal, audit, current_principal, require_staff

router = APIRouter(tags=["material"])
KINDS = ("lesson", "slide", "tts_script", "alternative", "misconception")
LEVELS = ("foundation", "standard", "advanced")
METHODS = ("explanation", "row_simulation", "count_table", "trace", "flashcards", "mindmap", "whiteboard", "story", "roleplay", "case",
           "application_sim", "printable")
CONTEXTS = ("shop", "college", "hospital", "factory", "saas", "admissions", "bank", "agriculture", "government")


def learner_version_ids(db: Session, p: Principal) -> set:
    rows = db.execute(select(Enrollment.version_id, Offering.current_version_id).join(Offering, Offering.id == Enrollment.offering_id)
                      .where(Enrollment.user_id == p.id, Enrollment.status == "active"))
    return {pin or cur for pin, cur in rows if pin or cur}


def readable_asset(db: Session, p: Principal, asset_id: uuid.UUID) -> Asset:
    """Staff see any asset in their tenant; learners see approved assets of the release they are enrolled on."""
    a = load_asset(db, p, asset_id)
    if p.any_role("admin", "coordinator", "faculty", "auditor"):
        return a
    if a.status != "approved" or a.version_id not in learner_version_ids(db, p):
        raise not_found("lesson")
    return a


@router.get("/versions/{version_id}/assets")
def list_assets(version_id: uuid.UUID, kind: str | None = None, node: str | None = None, language: str | None = None,
                db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    q = select(Asset).where(Asset.version_id == v.id)
    for col, val in ((Asset.kind, kind), (Asset.node_id, node), (Asset.language, language)):
        if val:
            q = q.where(col == val)
    rows = db.scalars(q.order_by(Asset.status == "rejected", Asset.node_id, Asset.key))
    return [assets.out(a, with_content=False) | {"title": a.content.get("title", "")} for a in rows]


@router.get("/lessons/{asset_id}")
def get_lesson(asset_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = readable_asset(db, p, asset_id)
    if a.kind != "lesson":
        raise not_found("lesson")
    siblings = db.scalars(select(Asset).where(Asset.version_id == a.version_id, Asset.node_id == a.node_id, Asset.kind == "lesson"))
    staff = p.any_role("admin", "coordinator", "faculty", "auditor")
    variants = [{"id": str(s.id), "level": s.level, "language": s.language, "status": s.status}
                for s in siblings if staff or s.status == "approved"]
    out = assets.out(a)
    if not staff:
        out.pop("checks", None)
    return out | {"variants": sorted(variants, key=lambda x: (x["language"], LEVELS.index(x["level"]) if x["level"] in LEVELS else 9))}


class AssetIn(BaseModel):
    node_id: str = Field(min_length=1, max_length=80)
    kind: str
    level: str = "standard"
    language: str = Field(default="en", pattern="^(en|te)$")
    method: str = ""
    content: dict
    allow_similar: bool = False


@router.post("/versions/{version_id}/assets", status_code=201)
def create_asset(version_id: uuid.UUID, body: AssetIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    if not p.any_role("admin", "coordinator", "faculty"):
        raise forbidden()
    v = load_version(db, p, version_id)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen. Create a new draft version to edit.")
    if body.kind not in KINDS or body.level not in LEVELS:
        raise ApiError(422, "invalid_asset", f"kind must be one of {KINDS}; level one of {LEVELS}")
    key = f"{body.kind}:{body.node_id}:{body.method or body.level}:{body.language}:{uuid.uuid4().hex[:6]}"
    if not body.allow_similar:
        same = db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == body.node_id, Asset.kind == body.kind,
                                              Asset.language == body.language))
        for s in same:
            if (sim := verify.similarity(s.content, body.content)) >= verify.PARAPHRASE:
                raise ApiError(409, "duplicate_paraphrase", "This reads as a paraphrase of existing material",
                               {"asset_id": str(s.id), "key": s.key, "similarity": round(sim, 3)})
    a, _ = assets.save(db, v, key, node_id=body.node_id, kind=body.kind, content=body.content, level=body.level, language=body.language,
                       method=body.method, origin="manual", status="draft", user_id=p.id, note="created")
    if checks := verify.checks_of(body.content):
        a.checks = verify.run_checks(checks)
    audit(db, request, p, "asset.create", "asset", a.id, key=key)
    db.commit()
    return assets.out(a)


class VideoIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    url: str = Field(min_length=10, max_length=500)
    start: int | None = Field(default=None, ge=0, le=36000)
    end: int | None = Field(default=None, gt=0, le=36000)
    note: str = Field(default="", max_length=500)


def video_out(a: Asset) -> dict:
    return {"id": str(a.id), "status": a.status} | {k: a.content.get(k) for k in ("title", "url", "start", "end", "note", "provider", "embed")}


@router.post("/versions/{version_id}/topics/{node_id}/videos", status_code=201)
def add_video(version_id: uuid.UUID, node_id: str, body: VideoIn, request: Request, db: Session = Depends(get_db),
              p: Principal = Depends(require_staff)):
    """Faculty attach a video they recommend for a topic. It is a draft until accepted in Review & release, like any material."""
    if not p.any_role("admin", "coordinator", "faculty"):
        raise forbidden()
    v = load_version(db, p, version_id)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen. Create a new draft version to add videos.")
    if not db.scalar(select(KnowledgeNode.id).where(KnowledgeNode.version_id == v.id, KnowledgeNode.external_id == node_id)):
        raise not_found("topic")
    try:
        media = videos.parse(body.url, body.start, body.end)
    except ValueError as e:
        raise ApiError(422, "invalid_video", str(e)) from e
    same = db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == node_id, Asset.kind == "video", Asset.status != "rejected"))
    if any(s.content.get("url") == body.url.strip() for s in same):
        raise ApiError(409, "duplicate_video", "This video is already attached to this topic")
    content = {"title": body.title.strip(), "url": body.url.strip(), "note": body.note.strip(), "added_by": p.user.display_name} | media
    a, _ = assets.save(db, v, f"video:{node_id}:{uuid.uuid4().hex[:8]}", node_id=node_id, kind="video", content=content, origin="manual",
                       status="draft", user_id=p.id, note="video link added")
    a.rights = "link"
    audit(db, request, p, "asset.video_add", "asset", a.id, node=node_id, provider=media["provider"])
    db.commit()
    return video_out(a)


@router.post("/assets/{asset_id}/verify")
def verify_asset(asset_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    a = load_asset(db, p, asset_id)
    checks = verify.checks_of(a.content)
    if not checks:
        raise ApiError(422, "no_checks", "This material has no numeric or SQL claims to check")
    a.checks = verify.run_checks(checks)
    if a.checks["failed"] and a.status == "approved":
        a.status = "needs_review"
    audit(db, request, p, "asset.verify", "asset", a.id, passed=a.checks["passed"], failed=a.checks["failed"])
    db.commit()
    return a.checks | {"status": a.status}


@router.get("/versions/{version_id}/catalogue")
def catalogue(version_id: uuid.UUID, node: str | None = None, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    q = select(Asset).where(Asset.version_id == v.id, Asset.kind.in_(("misconception", "alternative")))
    if node:
        q = q.where(Asset.node_id == node)
    rows = list(db.scalars(q.order_by(Asset.node_id, Asset.key)))
    return {"misconceptions": [a.content | {"asset_id": str(a.id)} for a in rows if a.kind == "misconception"],
            "alternatives": [{"asset_id": str(a.id), "node": a.node_id, "method": a.method, "title": a.content.get("title", ""),
                              "duration_min": a.content.get("duration_min"), "status": a.status,
                              "misconceptions": a.content.get("misconceptions", [])} for a in rows if a.kind == "alternative"]}


@router.get("/versions/{version_id}/nodes/{node}/variations")
def node_variations(version_id: uuid.UUID, node: str, cap: int = 100, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    rows = db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == node,
                                          or_(Asset.kind == "lesson", Asset.kind == "alternative")))
    existing = {(a.content.get("context") or "shop", a.level, a.method or "explanation") for a in rows}
    plan = verify.variations(list(CONTEXTS), list(LEVELS), list(METHODS), existing, cap=max(1, min(cap, 100)))
    return {"node": node, "count": len(plan), "existing": sum(x["exists"] for x in plan), "variations": plan}

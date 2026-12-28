"""Step 10: curated lessons, catalogues, variation planning, paraphrase dedupe and code verification."""
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import assets, explainer, illustrate, verify, videos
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
    return {"id": str(a.id), "status": a.status} | {k: a.content.get(k) for k in ("title", "url", "start", "end", "note", "provider", "embed", "ai", "seconds")}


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


class IllustrationIn(BaseModel):
    idea: str = Field(default="", max_length=300)  # blank: the picture idea the notes carry, else their analogy


def image_out(a: Asset) -> dict:
    return {"id": str(a.id), "status": a.status} | {k: a.content.get(k) for k in ("state", "url", "idea", "alt", "error", "model", "role")}


@router.post("/versions/{version_id}/topics/{node_id}/illustration", status_code=202)
def add_illustration(version_id: uuid.UUID, node_id: str, body: IllustrationIn, request: Request, db: Session = Depends(get_db),
                     p: Principal = Depends(require_staff)):
    """Draw one picture of a topic's analogy with the local image model. Free, about 40 seconds, saved as a draft that goes through Review & release."""
    if not p.any_role("admin", "coordinator", "faculty"):
        raise forbidden()
    v = load_version(db, p, version_id)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen. Create a new draft version to add pictures.")
    if not illustrate.available():
        raise ApiError(503, "no_image_model", "The local image model is not installed on this server")
    if not db.scalar(select(KnowledgeNode.id).where(KnowledgeNode.version_id == v.id, KnowledgeNode.external_id == node_id)):
        raise not_found("topic")
    mine = list(db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == node_id, Asset.kind == "image", Asset.status != "rejected")))
    if any(m.content.get("state") == "generating" for m in mine):
        raise ApiError(409, "already_drawing", "A picture for this topic is already being drawn")
    lesson = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.node_id == node_id, Asset.kind == "lesson", Asset.language == "en"))
    idea = body.idea.strip() or illustrate.idea_of(lesson.content if lesson else {})
    if not idea:
        raise ApiError(422, "no_idea", "These notes have no analogy to draw. Type what the picture should show.")
    content = {"idea": idea, "prompt": illustrate.STYLE + idea, "alt": f"Illustration: {idea[:140]}", "state": "generating", "url": None,
               "model": illustrate.NAME, "seed": len(mine) + 7, "added_by": p.user.display_name}
    key = f"image:{node_id}:{uuid.uuid4().hex[:8]}"
    a, _ = assets.save(db, v, key, node_id=node_id, kind="image", content=content, origin="ai", status="draft", user_id=p.id, note="picture requested")
    a.rights = "owned"  # drawn here by an Apache-2.0 model; the person who asks for it owns the result
    audit(db, request, p, "asset.illustration_add", "asset", a.id, node=node_id)
    db.commit()
    illustrate.start(a.id)
    return image_out(a)


@router.get("/versions/{version_id}/topics/{node_id}/illustrations")
def list_illustrations(version_id: uuid.UUID, node_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    rows = db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == node_id, Asset.kind == "image").order_by(Asset.updated_at.desc()))
    return {"available": illustrate.available(), "items": [image_out(a) for a in rows]}


def _media_file(db: Session, p: Principal, asset_id: uuid.UUID, kind: str, f, mime: str):
    """A generated file: staff can see any in their tenant; a learner only an approved one in a version they are enrolled in."""
    a = db.get(Asset, asset_id)
    ok = a is not None and a.kind == kind and a.tenant_id == p.tenant_id and (p.any_role("admin", "coordinator", "faculty", "auditor") or (
        a.status == "approved" and a.version_id in learner_version_ids(db, p)))
    if not ok or not f.exists():
        raise not_found("file")
    return FileResponse(f, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/images/{asset_id}")
def image_file(asset_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    return _media_file(db, p, asset_id, "image", illustrate.OUT / f"{asset_id}.png", "image/png")


@router.get("/clips/{asset_id}")
def clip_file(asset_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    return _media_file(db, p, asset_id, "video", explainer.OUT / f"{asset_id}.mp4", "video/mp4")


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

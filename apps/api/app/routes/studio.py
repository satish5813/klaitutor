"""Step 11: slide studio. Web preview, PPTX and print/PDF all render the same placed-slide JSON from app.slides."""
import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import assets, gateway, slides
from app.db import get_db
from app.errors import ApiError, forbidden
from app.models import Asset, Course, CourseVersion
from app.routes.courses import load_version
from app.routes.generation import load_asset
from app.security import Principal, audit, require_staff

router = APIRouter(tags=["studio"])


def _media(db: Session, version_id) -> dict:
    rows = db.scalars(select(Asset).where(Asset.version_id == version_id, Asset.kind == "image", Asset.status == "approved"))
    return {a.key: a.content.get("url") for a in rows if a.content.get("url") and a.rights in ("owned", "licensed", "open")}


def _deck_rows(db: Session, version_id, deck: str) -> list[Asset]:
    rows = db.scalars(select(Asset).where(Asset.version_id == version_id, Asset.kind == "slide", Asset.content["deck"].astext == deck,
                                          Asset.status != "rejected"))
    return sorted(rows, key=lambda a: a.content.get("n", 0))


def _tts(db: Session, slide: Asset) -> Asset | None:
    return db.scalar(select(Asset).where(Asset.version_id == slide.version_id, Asset.kind == "tts_script", Asset.depends_on.contains([slide.key])))


def _preview(db: Session, a: Asset, media: dict) -> dict:
    t = _tts(db, a)
    return {"asset": assets.out(a), "layout": slides.layout(a.content, media), "notes": a.content.get("speakerNotes", ""),
            "tts": {"id": str(t.id), "script": t.content.get("script", ""), "status": t.status} if t else None}


def _slide(db: Session, p: Principal, asset_id: uuid.UUID) -> Asset:
    a = load_asset(db, p, asset_id)
    if a.kind != "slide":
        raise ApiError(422, "not_a_slide", "This material is not a slide")
    return a


@router.get("/versions/{version_id}/decks")
def list_decks(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    media, decks = _media(db, v.id), {}
    for a in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.kind == "slide")):
        d = decks.setdefault(a.content.get("deck", a.node_id), {"deck": a.content.get("deck", a.node_id), "node": a.node_id, "language": a.language,
                                                                "slides": 0, "errors": 0, "statuses": {}, "first_id": None, "first_n": 10**6})
        d["slides"] += 1
        d["errors"] += len(slides.errors(slides.layout(a.content, media)))
        d["statuses"][a.status] = d["statuses"].get(a.status, 0) + 1
        if a.content.get("n", 0) < d["first_n"]:
            d["first_n"], d["first_id"] = a.content.get("n", 0), str(a.id)
    return sorted(({k: v for k, v in d.items() if k != "first_n"} for d in decks.values()), key=lambda d: d["deck"])


@router.get("/assets/{asset_id}/preview")
def preview(asset_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    a = _slide(db, p, asset_id)
    media = _media(db, a.version_id)
    deck = _deck_rows(db, a.version_id, a.content.get("deck", ""))
    return _preview(db, a, media) | {"deck": [{"id": str(s.id), "n": s.content.get("n"), "title": s.content.get("title", ""),
                                               "status": s.status, "errors": len(slides.errors(slides.layout(s.content, media)))} for s in deck]}


@router.get("/assets/{asset_id}/export")
def export(asset_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """The whole deck the slide belongs to, laid out, for PPTX / print. Refuses decks with layout errors."""
    a = _slide(db, p, asset_id)
    media = _media(db, a.version_id)
    deck = [_preview(db, s, media) for s in _deck_rows(db, a.version_id, a.content.get("deck", ""))]
    bad = [{"n": d["asset"]["content"].get("n"), "issues": slides.errors(d["layout"])} for d in deck if slides.errors(d["layout"])]
    if bad:
        raise ApiError(422, "slide_qa_failed", "Fix clipping, collisions, broken media or small text before exporting", {"slides": bad})
    v = db.get(CourseVersion, a.version_id)
    course = db.get(Course, v.course_id)
    audit(db, request, p, "deck.export", "asset", a.id, deck=a.content.get("deck"))
    db.commit()
    return {"deck": a.content.get("deck"), "course": f"{course.code} · {course.title}", "language": a.language, "is_demo": v.is_demo,
            "page": {"w": slides.W, "h": slides.H}, "slides": [{"n": d["asset"]["content"].get("n"), "title": d["asset"]["content"].get("title", ""),
                                                             "elements": d["layout"]["elements"], "notes": d["notes"],
                                                             "alt": d["asset"]["content"].get("altText", ""), "status": d["asset"]["status"]}
                                                            for d in deck]}


@router.post("/assets/{asset_id}/regenerate")
def regenerate(asset_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Redraft one slide through the model gateway. The rest of the deck is untouched; its TTS script goes stale."""
    if not p.any_role("admin", "coordinator", "faculty"):
        raise forbidden()
    a = _slide(db, p, asset_id)
    v = load_version(db, p, a.version_id)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen. Edit in a new draft version.")
    lesson = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.node_id == a.node_id, Asset.kind == "lesson",
                                           Asset.language == a.language, Asset.status == "approved"))
    spans = [{"id": lesson.key, "text": str(lesson.content)[:6000]}] if lesson else []
    try:
        r = gateway.generate(db, tenant_id=v.tenant_id, template="slides", purpose="studio:regenerate_slide", course_id=v.course_id,
                             spans=spans, inputs={"node": a.node_id, "slide_number": a.content.get("n"), "current_slide": a.content,
                                                  "language": a.language, "instruction": "Return exactly one replacement slide."})
    except gateway.AiUnavailable as e:
        db.commit()
        raise ApiError(503, "ai_unavailable", f"{e}. Edit the slide text directly instead.")
    if not r.data or not r.data.get("slides"):
        db.commit()
        raise ApiError(422, "regeneration_rejected", "The draft failed validation and was not saved", {"issues": r.issues})
    new = {**r.data["slides"][0], "n": a.content.get("n"), "deck": a.content.get("deck")}
    a, stale = assets.save(db, v, a.key, node_id=a.node_id, kind="slide", content=new, level=a.level, language=a.language,
                           origin="fixture" if r.provider == "fixture" else "ai", status="draft", user_id=p.id, note="regenerated one slide")
    audit(db, request, p, "slide.regenerate", "asset", a.id, invalidated=stale)
    db.commit()
    return _preview(db, a, _media(db, v.id)) | {"invalidated": stale}

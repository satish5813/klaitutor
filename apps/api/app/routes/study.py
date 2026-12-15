"""Step 12: learner-facing material per concept, retained positions and flashcard spaced review. No model calls."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import runner, slides
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Asset, CourseVersion, KnowledgeNode, LearnerPosition, Offering
from app.security import Principal, current_principal, load_offering

router = APIRouter(tags=["study"])
# hands-on first, then guided, then narrative, then reference
METHOD_ORDER = ["row_simulation", "count_table", "trace", "application_sim", "flashcards", "whiteboard", "case", "mindmap", "story", "roleplay", "printable"]
LEITNER_DAYS = [0, 1, 3, 7, 14, 30]  # box -> days until the card is due again


def learner_version(db: Session, p: Principal, offering_id: uuid.UUID) -> tuple[Offering, uuid.UUID]:
    off, enr = load_offering(db, p, offering_id)
    vid = (enr.version_id if enr else None) or off.current_version_id
    if vid is None:
        raise ApiError(409, "no_release", "This course has no published release yet")
    return off, vid


def _node(db: Session, vid, node_id: str) -> KnowledgeNode:
    n = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.external_id == node_id))
    if n is None:
        raise not_found("concept")
    return n


def _public(content: dict) -> dict:
    """Learner view: drop authoring checks and expected answers. Interactive checks are recomputed from the activity data."""
    out = {k: v for k, v in content.items() if k not in ("checks", "check", "source_excerpts", "issues", "reason", "skeleton", "draft")}
    if isinstance(out.get("data"), dict):
        out["data"] = {k: v for k, v in out["data"].items() if not k.startswith("expected")}
    return out


@router.get("/nodes/{node_id}/assets")
def node_assets(node_id: str, offering_id: uuid.UUID, language: str = "en", db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    node = _node(db, vid, node_id)
    rows = list(db.scalars(select(Asset).where(Asset.version_id == vid, Asset.node_id == node_id, Asset.status == "approved")))
    lessons = sorted((a for a in rows if a.kind == "lesson"), key=lambda a: (a.language != language, ["foundation", "standard", "advanced"].index(a.level)
                                                                              if a.level in ("foundation", "standard", "advanced") else 9))
    deck_lang = language if any(a.kind == "slide" and a.language == language for a in rows) else "en"
    deck = sorted((a for a in rows if a.kind == "slide" and a.language == deck_lang), key=lambda a: a.content.get("n", 0))
    tts = {k: a.content.get("script", "") for a in rows if a.kind == "tts_script" for k in a.depends_on}
    alts = sorted((a for a in rows if a.kind == "alternative"), key=lambda a: METHOD_ORDER.index(a.method) if a.method in METHOD_ORDER else 99)
    return {
        "node": {"id": node.external_id, "name": node.name, "name_te": node.name_te, "kind": node.kind},
        "offering": {"id": str(off.id), "title": off.title}, "version_id": str(vid), "is_demo": db.get(CourseVersion, vid).is_demo,
        "lessons": [{"id": str(a.id), "level": a.level, "language": a.language, "content": _public(a.content)} for a in lessons],
        "slides": {"language": deck_lang, "fallback": deck_lang != language,
                   "items": [{"id": str(a.id), "n": a.content.get("n"), "title": a.content.get("title", ""), "elements": slides.layout(a.content)["elements"],
                              "notes": a.content.get("speakerNotes", ""), "tts": tts.get(a.key, a.content.get("speakerNotes", ""))} for a in deck]},
        "alternatives": [{"id": str(a.id), "method": a.method, "content": _public(a.content)} for a in alts] + _mindmap(rows, alts, language, node.name),
        "videos": [{"id": str(a.id)} | {k: a.content.get(k) for k in ("title", "url", "start", "end", "note", "provider", "embed")}
                   for a in sorted((a for a in rows if a.kind == "video"), key=lambda a: a.updated_at or datetime.min.replace(tzinfo=UTC))],
    }


def _mindmap(rows: list[Asset], alts: list[Asset], language: str, name: str) -> list[dict]:
    """A built mind map (approved) shown as the Mind map format, unless a hand-made one exists."""
    if any(a.method == "mindmap" for a in alts):
        return []
    maps = sorted((a for a in rows if a.kind == "mindmap" and a.content.get("branches")), key=lambda a: a.language != language)
    return [{"id": str(a.id), "method": "mindmap", "content": {"title": "Mind map", "center": a.content.get("central") or name,
             "branches": [{"label": b["label"], "children": b.get("points", [])} for b in a.content["branches"]]}} for a in maps[:1]]


class PositionIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(min_length=1, max_length=80)
    format: str = Field(min_length=1, max_length=60, pattern=r"^[a-z_]+(:[A-Za-z0-9_.:-]+)?$")
    position: dict


@router.put("/position")
def put_position(body: PositionIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    _, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    if len(str(body.position)) > 4000:
        raise ApiError(422, "position_too_large", "Position must be small")
    row = db.scalar(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid,
                                                  LearnerPosition.node_id == body.node_id, LearnerPosition.format == body.format))
    if row is None:
        row = LearnerPosition(tenant_id=p.tenant_id, user_id=p.id, version_id=vid, node_id=body.node_id, format=body.format)
        db.add(row)
    row.position, row.updated_at = body.position, datetime.now(UTC)
    db.commit()
    return {"format": row.format, "position": row.position, "updated_at": row.updated_at.isoformat()}


@router.get("/position")
def get_position(offering_id: uuid.UUID, node_id: str, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    _, vid = learner_version(db, p, offering_id)
    rows = list(db.scalars(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid,
                                                         LearnerPosition.node_id == node_id)))
    last = max(rows, key=lambda r: r.updated_at or datetime.min.replace(tzinfo=UTC), default=None)
    return {"last_format": last.format if last else None, "formats": {r.format: r.position for r in rows}}


class ReviewIn(BaseModel):
    offering_id: uuid.UUID
    asset_id: uuid.UUID
    card: int = Field(ge=0, le=500)
    grade: str = Field(pattern="^(again|good|easy)$")


@router.post("/flashcards/review")
def review_card(body: ReviewIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Leitner boxes: again → box 0 (due now), good → +1 box, easy → +2 boxes."""
    _, vid = learner_version(db, p, body.offering_id)
    a = db.get(Asset, body.asset_id)
    if not a or a.version_id != vid or a.status != "approved" or a.method != "flashcards":
        raise not_found("flashcards")
    if body.card >= len(a.content.get("cards", [])):
        raise ApiError(422, "unknown_card", "No such card")
    fmt = f"flashcards:{a.key}"
    row = db.scalar(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid,
                                                  LearnerPosition.node_id == a.node_id, LearnerPosition.format == fmt))
    if row is None:
        row = LearnerPosition(tenant_id=p.tenant_id, user_id=p.id, version_id=vid, node_id=a.node_id, format=fmt, position={})
        db.add(row)
    boxes = dict(row.position.get("boxes", {}))
    box = {"again": 0, "good": boxes.get(str(body.card), {}).get("box", 0) + 1, "easy": boxes.get(str(body.card), {}).get("box", 0) + 2}[body.grade]
    box = min(box, len(LEITNER_DAYS) - 1)
    now = datetime.now(UTC)
    boxes[str(body.card)] = {"box": box, "due": (now + timedelta(days=LEITNER_DAYS[box])).isoformat()}
    row.position, row.updated_at = {**row.position, "boxes": boxes}, now
    db.commit()
    due = sorted(i for i in range(len(a.content["cards"])) if str(i) not in boxes or boxes[str(i)]["due"] <= now.isoformat())
    return {"card": body.card, "box": box, "due": boxes[str(body.card)]["due"], "due_now": due}


class SqlTry(BaseModel):
    offering_id: uuid.UUID
    asset_id: uuid.UUID
    query: str = Field(min_length=1, max_length=2000)


@router.post("/activities/sql")
def try_sql(body: SqlTry, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Run a learner's query against an activity's disposable fixture. Read-only; nothing is stored or graded."""
    _, vid = learner_version(db, p, body.offering_id)
    a = db.get(Asset, body.asset_id)
    check = (a.content.get("check") if a else None) or {}
    if not a or a.version_id != vid or a.status != "approved" or not check.get("setup"):
        raise not_found("activity")
    try:
        r = runner.sql(check["setup"], body.query)
    except runner.RunnerUnavailable as e:
        raise ApiError(503, "runner_unavailable", str(e))
    if not r["ok"]:  # query errors are feedback for the learner
        return {"ok": False, "error": r.get("error", "The query could not be run."), "rows": []}
    got = r["rows"]
    exp = check.get("expect_rows")
    return {"ok": True, "rows": got[:50], "matches": None if exp is None else sorted(map(repr, got)) == sorted(map(repr, exp))}

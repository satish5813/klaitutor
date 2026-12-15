"""Topic board: every topic of a course version as a card with what is ready (notes, slides, mind map, quiz) and what is
being written right now, plus one topic's material for the preview popup. Staff only: quiz answers are included."""
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import coursemap, diagnostic, gaps, scoring, slides
from app.db import get_db
from app.errors import not_found
from app.models import Asset, Build, Item, Job, KnowledgeNode
from app.routes.courses import load_version
from app.routes.material import video_out
from app.routes.studio import _deck_rows, _media
from app.security import Principal, require_staff

router = APIRouter(tags=["topics"])
PARTS = {"notes": "lesson", "slides": "slide_deck", "mindmap": "mindmap"}


def _state(a: Asset | None, writing: bool) -> str:
    if writing:
        return "writing"
    if a is None:
        return "missing"
    if a.origin == "template" or set(a.content or {}) <= {"issues"}:
        return "outline"  # the AI stopped or its answer was cut off; written again on the next run
    return "approved" if a.status == "approved" else "check" if a.status == "needs_review" else "ready"


@router.get("/versions/{version_id}/course-map")
def course_map(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    return coursemap.build(db, load_version(db, p, version_id))


@router.get("/versions/{version_id}/topic-board")
def topic_board(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    nodes = list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id).order_by(KnowledgeNode.position)))
    by_id = {n.external_id: n for n in nodes}
    found = {(a.node_id, a.kind): a for a in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.language == "en",
                                                                            Asset.kind.in_(PARTS.values())))}
    for a in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.language == "en", Asset.kind == "slide")):
        found.setdefault((a.node_id, "slide_deck"), a)  # hand-made slides without a deck record still count
    quiz: dict[str, int] = {}
    for ks in db.scalars(select(Item.knowledge_ids).where(Item.version_id == v.id, Item.status != "rejected")):
        for k in ks:
            quiz[k] = quiz.get(k, 0) + 1
    busy: dict[str, set] = {}
    for j in db.scalars(select(Job).join(Build, Build.id == Job.build_id).where(Build.version_id == v.id, Job.status.in_(("queued", "running")),
                                                                                Build.status == "running")):
        if node := (j.payload or {}).get("node"):
            busy.setdefault(node, set()).add({"write": "notes", "slides": "slides", "mindmap": "mindmap"}.get(j.payload.get("template"), "notes"))

    def group(n: KnowledgeNode) -> str:
        seen, cur = 0, n
        while cur and seen < 6:
            if cur.kind in ("module", "cluster"):
                return cur.name
            cur, seen = by_id.get(cur.parent_external_id or ""), seen + 1
        return "Prerequisite topics" if n.kind == "foundation" else "Topics"

    topics = []
    for n in nodes:
        if n.kind not in ("concept", "foundation"):
            continue
        parts = {k: _state(found.get((n.external_id, kind)), k in busy.get(n.external_id, set())) for k, kind in PARTS.items()}
        parts["quiz"] = "ready" if quiz.get(n.external_id) else "missing"
        topics.append({"id": n.external_id, "name": n.name, "kind": n.kind, "group": group(n), "btl": (n.attrs or {}).get("btl"),
                       "co": (n.attrs or {}).get("co"), "questions": quiz.get(n.external_id, 0), "parts": parts,
                       "done": sum(s in ("ready", "check", "approved") for s in parts.values())})
    total = 4 * len(topics)
    done = sum(t["done"] for t in topics)
    count = {k: sum(t["parts"][k] in ("ready", "check", "approved") for t in topics) for k in ("notes", "slides", "mindmap", "quiz")}
    return {"topics": topics, "total": total, "done": done, "percent": round(100 * done / total) if total else 0, "count": count,
            "writing": sorted(busy), "autopilot": (v.meta or {}).get("autopilot")}


@router.get("/versions/{version_id}/topics/{node_id}")
def topic_detail(version_id: uuid.UUID, node_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    n = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.external_id == node_id))
    if not n:
        raise not_found("topic")
    a = {x.kind: x for x in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == node_id, Asset.language == "en",
                                                           Asset.kind.in_((*PARTS.values(), "slide"))))}

    def part(kind: str) -> dict | None:
        x = a.get(kind)
        return {"id": str(x.id), "status": x.status, "origin": x.origin, "content": x.content} if x else None

    media, deck = _media(db, v.id), []
    first = a.get("slide")
    if first:
        deck = [{"id": str(s.id), "n": s.content.get("n"), "title": s.content.get("title", ""), "elements": slides.layout(s.content, media)["elements"],
                 "notes": s.content.get("speakerNotes", ""), "status": s.status} for s in _deck_rows(db, v.id, first.content.get("deck", ""))]
    names = diagnostic.names_for(db, v.id)
    items = [{"id": str(i.id), "type": i.type, "stem": i.stem, "key": (i.scoring or {}).get("key"), "solution": (i.scoring or {}).get("solution"),
              "why_wrong": (i.scoring or {}).get("why_wrong") or {}, "status": i.status, "difficulty": i.difficulty, "btl": i.btl,
              "stage": gaps.stage(i.difficulty), "needs": [{"node": x, "name": names.get(x, x)} for x in (i.scoring or {}).get("needs") or []]}
             for i in sorted(db.scalars(select(Item).where(Item.version_id == v.id, Item.knowledge_ids.contains([node_id]), Item.status != "rejected")),
                             key=lambda i: (i.difficulty, i.external_id))]
    return {"id": n.external_id, "name": n.name, "kind": n.kind, "btl": (n.attrs or {}).get("btl"), "co": (n.attrs or {}).get("co"),
            "notes": part("lesson"), "mindmap": part("mindmap"), "deck": part("slide_deck") or part("slide"), "slides": deck,
            "slide_id": deck[0]["id"] if deck else None, "quiz": items, "version_status": v.status,
            "videos": [video_out(x) for x in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == node_id, Asset.kind == "video",
                                                                             Asset.status != "rejected").order_by(Asset.updated_at))]}


class QuizCheckIn(BaseModel):
    answers: dict[str, int | None]  # item id -> chosen option


@router.post("/versions/{version_id}/topics/{node_id}/quiz-check")
def quiz_check(version_id: uuid.UUID, node_id: str, body: QuizCheckIn, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Try a topic's questions as a learner would: score by key, then the same staged gap report learners get. Nothing is stored."""
    v = load_version(db, p, version_id)
    rows, marks = [], {}
    for i in db.scalars(select(Item).where(Item.version_id == v.id, Item.knowledge_ids.contains([node_id]), Item.status != "rejected")):
        got = body.answers.get(str(i.id))
        ok = None if got is None else scoring.score(i, {"value": got})["correct"]
        marks[str(i.id)] = ok
        rows.append({"difficulty": i.difficulty, "correct": ok, "needs": (i.scoring or {}).get("needs") or []})
    return {"correct": marks, "report": gaps.report(rows, diagnostic.names_for(db, v.id))}

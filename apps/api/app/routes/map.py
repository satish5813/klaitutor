"""Step 15: the study map. One batched read for the whole graph; a separate read for the inspector."""
import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import coursemap, graph, progress
from app.db import get_db
from app.errors import not_found
from app.models import Asset, Course, CourseVersion, Mapping, OrgUnit, OutcomeLink
from app.routes.study import demo_media, learner_version
from app.security import Principal, current_principal

router = APIRouter(tags=["map"])


def _org_chain(db: Session, unit_id) -> list[dict]:
    out = []
    while unit_id and len(out) < 6:
        u = db.get(OrgUnit, unit_id)
        if not u:
            break
        out.append({"kind": u.kind, "name": u.name})
        unit_id = u.parent_id
    return list(reversed(out))


@router.get("/offerings/{offering_id}/my-map")
def my_map(offering_id: uuid.UUID, response: Response, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    v, course = db.get(CourseVersion, vid), db.get(Course, off.course_id)
    data = progress.load(db, p.id, vid)
    names = {n.external_id: n.name for n in data["nodes"]}
    root = next((n for n in data["nodes"] if n.kind == "course"), None)
    view = next((x.position for x in data["positions"] if x.format == "map" and root and x.node_id == root.external_id), None)
    recent = max((x for x in data["positions"] if x.format != "map"), key=lambda x: x.updated_at, default=None)
    response.headers["Cache-Control"] = "no-store"  # evidence overlays change after every attempt
    nodes = [progress.node_summary(data, n, names) for n in data["nodes"]]
    dm = demo_media(db, v)
    for n in nodes:
        if n["id"] in dm:
            n["demo_media"] = dm[n["id"]]
    learnable = [n for n in nodes if n["kind"] in progress.LEARNABLE]
    current = recent.node_id if recent else next((n["id"] for n in learnable if n["kind"] == "concept" and n["status"] != "verified"), None)
    return {
        "offering": {"id": str(off.id), "title": off.title}, "course": {"id": str(course.id), "code": course.code, "title": course.title},
        "programme": _org_chain(db, off.cohort_id), "version": {"id": str(v.id), "number": v.number, "label": v.label, "is_demo": v.is_demo},
        "root": root.external_id if root else None, "nodes": nodes, "edges": data["edges"], "current_node": current, "viewport": (view or {}).get("viewport"),
        "summary": {s: sum(1 for n in learnable if n["status"] == s) for s in ("unknown", "learning", "developing", "support", "verified", "revision")},
        "state_version": max((s.updated_at.isoformat() for s in data["states"].values() if s.updated_at), default=None),
    }


@router.get("/offerings/{offering_id}/syllabus-map")
def syllabus_map(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    course = db.get(Course, off.course_id)
    return {**coursemap.build(db, db.get(CourseVersion, vid)), "course": {"code": course.code, "title": course.title}, "offering": str(off.id)}


@router.get("/nodes/{node_id}/context")
def node_context(node_id: str, offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    data = progress.load(db, p.id, vid)
    by_id = {n.external_id: n for n in data["nodes"]}
    n = by_id.get(node_id)
    if n is None:
        raise not_found("concept")
    names = {k: x.name for k, x in by_id.items()}
    base = progress.node_summary(data, n, names)
    lesson = db.scalar(select(Asset).where(Asset.version_id == vid, Asset.node_id == node_id, Asset.kind == "lesson", Asset.status == "approved",
                                           Asset.language == "en", Asset.level == "standard"))
    lc = lesson.content if lesson else {}
    states = progress.status_map(data)
    pre = [{"id": x, "name": names.get(x, x), "status": states.get(x, "unknown")} for x in graph.prerequisites(data["edges"], node_id)]
    dep = [{"id": x, "name": names.get(x, x), "status": states.get(x, "unknown")} for x in graph.dependents(data["edges"], node_id)]
    co = n.attrs.get("co")
    mapped = db.scalar(select(Mapping).where(Mapping.version_id == vid, Mapping.knowledge_id == node_id, Mapping.target_type == "concept"))
    po_links = list(db.scalars(select(OutcomeLink).where(OutcomeLink.version_id == vid, OutcomeLink.co_code == (co or ""))))
    alts = list(db.scalars(select(Asset).where(Asset.version_id == vid, Asset.node_id == node_id, Asset.kind == "alternative", Asset.status == "approved")))
    minutes = sum(int(a.content.get("duration_min") or 0) for a in alts)
    last_fmt = max((x for x in data["positions"] if x.node_id == node_id and x.format not in ("map", "pins", "unclear")),
                   key=lambda x: x.updated_at, default=None)
    c = base.get("assets") or progress.counts(data, node_id)
    kinds = (("lessons", "notes"), ("slides", "slides"), ("practice_items", "practice questions"), ("alternatives", "other ways to learn"))
    missing = [label for key, label in kinds if not c.get(key)]
    actions = [
        {"kind": "learn", "available": bool(c["lessons"] or c["slides"]), "reason": None if c["lessons"] or c["slides"] else "Notes are still being prepared"},
        {"kind": "resume", "available": last_fmt is not None, "format": last_fmt.format.split(":")[0] if last_fmt else None,
         "reason": None if last_fmt else "You have not started this yet"},
        {"kind": "assess", "available": bool(c["diagnostic_items"]), "reason": None if c["diagnostic_items"] else "No approved check questions yet"},
        {"kind": "alternative", "available": bool(alts), "methods": sorted({a.method for a in alts}),
         "reason": None if alts else "No alternative activities yet"},
        {"kind": "practice", "available": bool(c["practice_items"]), "reason": None if c["practice_items"] else "No approved practice questions yet"},
        {"kind": "review", "available": bool(base.get("unmet")) or base.get("status") == "revision",
         "reason": None if base.get("unmet") or base.get("status") == "revision" else "Nothing is due for review"},
    ]
    return base | {
        "what": lc.get("what"), "why": lc.get("why"), "where_used": lc.get("where_used") or [], "expected_output": lc.get("target"),
        "group": by_id[n.parent_external_id].name if n.parent_external_id in by_id else None,
        "prerequisites": pre, "dependents": dep,
        "outcomes": {"co": co, "co_source": mapped.source if mapped else None, "po": [{"po": x.po_code, "approved": x.approved} for x in po_links],
                     "po_status": "approved" if any(x.approved for x in po_links) else "pending faculty review"},
        "estimated_minutes": minutes or None, "missing": missing, "actions": actions,
        "access": {"reading_open": True, "note": "Reading is always open. Status describes evidence, not permission."},
    }

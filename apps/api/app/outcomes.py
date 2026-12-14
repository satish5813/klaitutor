"""Outcome mapping rules: coverage matrix, publication blockers, evidence de-duplication."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CourseVersion, KnowledgeNode, Mapping, Outcome, OutcomeLink


def matrix(db: Session, v: CourseVersion) -> dict:
    cos = list(db.scalars(select(Outcome).where(Outcome.version_id == v.id, Outcome.kind == "CO").order_by(Outcome.code)))
    pos = list(db.scalars(select(Outcome).where(Outcome.version_id == v.id, Outcome.kind.in_(("PO", "PSO")))
                          .order_by(Outcome.kind, Outcome.code)))
    links = list(db.scalars(select(OutcomeLink).where(OutcomeLink.version_id == v.id)))
    maps = list(db.scalars(select(Mapping).where(Mapping.version_id == v.id)))
    concepts = list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id,
                                                           KnowledgeNode.kind.in_(("concept", "competency")))))
    by_concept = {m.knowledge_id: m for m in maps if m.target_type == "concept"}
    rows = []
    for c in sorted(concepts, key=lambda n: (n.attrs.get("week") or 0, n.position)):
        m = by_concept.get(c.external_id)
        evidence = [x for x in maps if x.knowledge_id == c.external_id and x.target_type != "concept"]
        rows.append({"knowledge_id": c.external_id, "name": c.name, "co": m.co_code if m else None,
                     "btl": m.btl if m else None, "required": m.required if m else True,
                     "items": {t: sum(1 for x in evidence if x.target_type == t)
                               for t in ("slide", "exercise", "question", "rubric_criterion")},
                     "source": m.source if m else ""})
    covered = {(r["co"]) for r in rows if r["co"]}
    return {
        "cos": [{"code": o.code, "text": o.text, "target_btl": o.target_btl, "official": o.official, "source": o.source} for o in cos],
        "pos": [{"kind": o.kind, "code": o.code, "text": o.text, "official": o.official, "source": o.source} for o in pos],
        "links": [{"co": lk.co_code, "po": lk.po_code, "strength": lk.strength, "approved": lk.approved} for lk in links],
        "rows": rows,
        "uncovered_cos": [o.code for o in cos if o.code not in covered],
        "unassessed_concepts": [r["knowledge_id"] for r in rows if r["co"] and not r["items"]["question"]],
    }


def publication_blockers(db: Session, v: CourseVersion) -> list[dict]:
    """Issues that block an *official* release. Demo releases may still publish, labelled as demo."""
    m = matrix(db, v)
    out = []
    for r in m["rows"]:
        if r["required"] and (not r["co"] or not r["btl"]):
            out.append({"code": "mapping_incomplete", "ref": r["knowledge_id"], "detail": "CO and target BTL required"})
    for co in m["uncovered_cos"]:
        out.append({"code": "co_uncovered", "ref": co, "detail": "No concept maps to this CO"})
    if not m["pos"] or not any(p["official"] for p in m["pos"]):
        out.append({"code": "po_unconfirmed", "ref": "PO", "detail": "Official PO/PSO codes have not been confirmed"})
    if not any(lk["approved"] for lk in m["links"]):
        out.append({"code": "co_po_unapproved", "ref": "CO-PO", "detail": "No approved CO-PO links"})
    for co in m["cos"]:
        if not co["text"]:
            out.append({"code": "co_statement_missing", "ref": co["code"], "detail": "CO statement pending"})
    return out


def distinct_evidence(rows: list[dict]) -> list[dict]:
    """One observation per (learner, item): a shared question answered on repeated attempts counts once (latest)."""
    latest: dict[tuple, dict] = {}
    for r in sorted(rows, key=lambda r: r["at"]):
        latest[(r["learner"], r["item"])] = r
    return list(latest.values())

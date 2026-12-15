"""Course map: topics by CO, module and week, each tied to its course-page section, with prerequisites that carry evidence.

`apply` writes a reviewed map spec (JSON) into a draft version: section references on topics, extra topics folded into the
syllabus topic that covers them, and the prerequisite links replaced by the spec's links (approved, with evidence). The old
links and folded topics are kept in the audit row, so the change can be undone. `build` returns the map for the A3 page.
No model is involved. Run: python -m app.coursemap VERSION_ID SPEC.json [ACTOR_ID]"""
import json
import sys
import uuid

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app import graph
from app.models import Asset, AuditLog, CourseVersion, Item, KnowledgeEdge, KnowledgeNode, Outcome

TOPIC_KINDS = ("concept", "foundation")


def problems(nodes: dict[str, KnowledgeNode], spec: dict) -> list[str]:
    out = [f"unknown topic {t}" for t in [*spec.get("topics", {}), *spec.get("weeks", {})] if t not in nodes]
    for k, f in spec.get("fold", {}).items():
        if k in nodes and f["into"] not in nodes:
            out.append(f"{k} folds into unknown {f['into']}")
    folded = set(spec.get("fold", {}))
    for e in spec.get("prerequisites", []):
        for end in (e["from"], e["to"]):
            if end not in nodes or end in folded:
                out.append(f"link {e['from']} -> {e['to']}: {end} is not a topic")
        if not (e.get("evidence") or "").strip():
            out.append(f"link {e['from']} -> {e['to']} has no evidence")
    if cyc := graph.find_cycle([(e["from"], e["to"]) for e in spec.get("prerequisites", [])]):
        out.append("prerequisites form a cycle: " + " -> ".join(cyc))
    return out


def apply(db: Session, v: CourseVersion, spec: dict, actor_id=None) -> dict:
    if v.status != "draft":
        raise ValueError("the course map can only change in a draft version")
    nodes = {n.external_id: n for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id))}
    if bad := problems(nodes, spec):
        raise ValueError("; ".join(bad))
    for wid, w in spec.get("weeks", {}).items():
        if wid in nodes:
            nodes[wid].attrs = {**(nodes[wid].attrs or {}), **{k: w[k] for k in ("syllabus", "practical", "milestone") if w.get(k)}}
            flag_modified(nodes[wid], "attrs")
    for tid, t in spec.get("topics", {}).items():
        nodes[tid].attrs = {**(nodes[tid].attrs or {}), "sections": t["sections"], "checks": t.get("checks") or []}
        flag_modified(nodes[tid], "attrs")
    folded, retired = [], []
    for fid, f in spec.get("fold", {}).items():
        n = nodes.get(fid)
        if n is None:
            continue  # already folded
        edges = list(db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id,
                                                            or_(KnowledgeEdge.source_id == fid, KnowledgeEdge.target_id == fid))))
        folded.append({"id": fid, "name": n.name, "kind": n.kind, "parent": n.parent_external_id, "attrs": n.attrs, "into": f["into"], "why": f["why"],
                       "edges": [{"from": e.source_id, "to": e.target_id, "type": e.type, "status": e.status, "evidence": e.evidence} for e in edges]})
        parent = nodes[f["into"]]
        parent.attrs = {**(parent.attrs or {}), "covers": [*(parent.attrs or {}).get("covers", []), {"name": n.name, "why": f["why"]}]}
        flag_modified(parent, "attrs")
        for e in edges:
            db.delete(e)
        for it in db.scalars(select(Item).where(Item.version_id == v.id, Item.knowledge_ids.contains([fid]), Item.status == "draft")):
            it.status = "rejected"
            retired.append(it.external_id)
        for a in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == fid, Asset.status != "rejected")):
            a.status = "rejected"
            retired.append(a.key)
        db.delete(n)
    old = [{"from": e.source_id, "to": e.target_id, "status": e.status, "evidence": e.evidence}
           for e in db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id, KnowledgeEdge.type == "requires"))]
    db.execute(delete(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id, KnowledgeEdge.type == "requires"))
    for e in spec.get("prerequisites", []):
        db.add(KnowledgeEdge(tenant_id=v.tenant_id, version_id=v.id, source_id=e["from"], target_id=e["to"], type="requires",
                             status="approved", evidence=f"{e['why']} | {e['evidence']}"))
    out = {"topics": len(spec.get("topics", {})), "folded": [f["id"] for f in folded], "retired_items": retired,
           "links_before": len(old), "links_after": len(spec.get("prerequisites", []))}
    db.add(AuditLog(tenant_id=v.tenant_id, actor_id=actor_id, action="coursemap.apply", target_type="course_version", target_id=str(v.id),
                    detail={**out, "source": spec.get("source"), "undo": {"folded": folded, "links": old}}))
    db.flush()
    return out


def build(db: Session, v: CourseVersion) -> dict:
    """The map for the A3 page: COs as columns, modules and weeks inside, topics with sections and direct and all prerequisites."""
    nodes = list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id).order_by(KnowledgeNode.position)))
    edges = [{"source_id": s, "target_id": t, "type": ty, "evidence": ev} for s, t, ty, ev in db.execute(
        select(KnowledgeEdge.source_id, KnowledgeEdge.target_id, KnowledgeEdge.type, KnowledgeEdge.evidence).where(
            KnowledgeEdge.version_id == v.id, KnowledgeEdge.type == "requires"))]
    why = {(e["source_id"], e["target_id"]): e["evidence"] for e in edges}

    def topic(n: KnowledgeNode) -> dict:
        a = n.attrs or {}
        direct = graph.prerequisites(edges, n.external_id)
        return {"id": n.external_id, "name": n.name, "kind": n.kind, "co": a.get("co"), "btl": a.get("btl"), "sections": a.get("sections") or [],
                "covers": a.get("covers") or [], "direct": [{"id": p, "why": why.get((p, n.external_id), "")} for p in direct],
                "all": graph.ancestors(edges, n.external_id), "used_by": graph.dependents(edges, n.external_id)}

    cos = {o.code: {"code": o.code, "text": o.text, "btl": o.target_btl}
           for o in db.scalars(select(Outcome).where(Outcome.version_id == v.id, Outcome.kind == "CO").order_by(Outcome.code))}
    modules = []
    for m in (n for n in nodes if n.kind == "module"):
        weeks = []
        for w in (n for n in nodes if n.kind == "week" and n.parent_external_id == m.external_id):
            weeks.append({"id": w.external_id, "name": w.name, "syllabus": (w.attrs or {}).get("syllabus"), "practical": (w.attrs or {}).get("practical"),
                          "milestone": (w.attrs or {}).get("milestone"), "topics": [topic(n) for n in nodes if n.parent_external_id == w.external_id
                                                                          and n.kind in TOPIC_KINDS]})
        loose = [topic(n) for n in nodes if n.parent_external_id == m.external_id and n.kind in TOPIC_KINDS]
        if loose:
            weeks.append({"id": f"{m.external_id}-other", "name": "Not placed in a week", "topics": loose})
        cs = sorted({t["co"] for w in weeks for t in w["topics"] if t["co"]})
        modules.append({"id": m.external_id, "name": m.name, "cos": cs, "weeks": weeks})
    earlier = [{"id": c.external_id, "name": c.name, "topics": [topic(n) for n in nodes if n.parent_external_id == c.external_id and n.kind in TOPIC_KINDS]}
               for c in nodes if c.kind == "cluster"]
    names = {n.external_id: n.name for n in nodes}
    return {"cos": list(cos.values()), "modules": modules, "earlier": earlier, "names": names,
            "links": len(edges), "evidence_missing": sum(not (e["evidence"] or "").strip() for e in edges)}


if __name__ == "__main__":
    from app.db import SessionLocal
    with SessionLocal() as s:
        ver = s.get(CourseVersion, uuid.UUID(sys.argv[1]))
        res = apply(s, ver, json.load(open(sys.argv[2], encoding="utf-8")), uuid.UUID(sys.argv[3]) if len(sys.argv) > 3 else None)
        s.commit()
        print(json.dumps(res, indent=1))

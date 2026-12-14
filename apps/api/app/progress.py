"""Learner-facing map data: one batched read per request, plus a deterministic next-action rule.

`next_action` is the map's display rule. Decisions that change a learner's state (status, mastery) are made only by
the rule engine (step 17), never here and never by a model."""
from collections import Counter, defaultdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import graph
from app.models import Asset, Item, KnowledgeEdge, KnowledgeNode, KnowledgeState, LearnerPosition

LEARNABLE = ("concept", "foundation")


def load(db: Session, user_id, version_id) -> dict:
    """Everything the map needs in a fixed number of queries, independent of graph size."""
    nodes = list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == version_id).order_by(KnowledgeNode.position)))
    edges = [{"source_id": s, "target_id": t, "type": ty} for s, t, ty in
             db.execute(select(KnowledgeEdge.source_id, KnowledgeEdge.target_id, KnowledgeEdge.type).where(KnowledgeEdge.version_id == version_id))]
    states = {s.node_id: s for s in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == user_id, KnowledgeState.version_id == version_id))}
    assets: dict[str, Counter] = defaultdict(Counter)
    methods: dict[str, list[str]] = defaultdict(list)
    for node, kind, method, lang in db.execute(select(Asset.node_id, Asset.kind, Asset.method, Asset.language)
                                               .where(Asset.version_id == version_id, Asset.status == "approved")):
        if kind in ("lesson", "slide", "alternative"):
            assets[node][f"{kind}:{lang}"] += 1
        if kind == "alternative":
            methods[node].append(method)
    items: dict[str, Counter] = defaultdict(Counter)
    for kids, mode in db.execute(select(Item.knowledge_ids, Item.mode).where(Item.version_id == version_id, Item.status == "approved")):
        for k in kids:
            items[k]["practice" if mode in ("practice", "both") else "controlled"] += 1
            items[k]["all"] += 1
    positions = list(db.scalars(select(LearnerPosition).where(LearnerPosition.user_id == user_id, LearnerPosition.version_id == version_id)))
    return {"nodes": nodes, "edges": edges, "states": states, "assets": assets, "methods": methods, "items": items, "positions": positions}


def counts(data: dict, node_id: str) -> dict:
    a, i = data["assets"][node_id], data["items"][node_id]
    return {"lessons": sum(v for k, v in a.items() if k.startswith("lesson:")), "slides": sum(v for k, v in a.items() if k.startswith("slide:")),
            "alternatives": sum(v for k, v in a.items() if k.startswith("alternative:")), "practice_items": i["practice"],
            "diagnostic_items": i["all"], "telugu": sum(v for k, v in a.items() if k.endswith(":te"))}


def material(c: dict) -> str:
    """Label for learners: ready (notes or slides and practice), partial, or in_preparation (nothing approved yet)."""
    teach, practise = bool(c["lessons"] or c["slides"]), bool(c["practice_items"])
    return "ready" if teach and practise else "partial" if teach or practise or c["alternatives"] else "in_preparation"


def status_map(data: dict) -> dict[str, str]:
    return {k: s.status for k, s in data["states"].items()}


def next_action(node_id: str, status: str, ready: dict, c: dict, methods: list[str], names: dict) -> dict:
    if ready["unmet"]:
        p = ready["unmet"][0]
        return {"kind": "review", "node": p, "reason": f"Your evidence shows a gap in {names.get(p, p)}, which this builds on. Review it first; "
                                                        f"you can still read this concept's notes."}
    if status == "unknown" and c["diagnostic_items"]:
        why = "No evidence yet" + (f" for this or {len(ready['unassessed'])} of its prerequisites" if ready["unassessed"] else "")
        return {"kind": "assess", "node": node_id, "reason": f"{why}. A short check shows where to start."}
    if status == "support" and methods:
        return {"kind": "alternative", "node": node_id, "method": methods[0], "reason": "Recent answers show a gap. Try a different way of learning it."}
    if status == "revision":
        return {"kind": "review", "node": node_id, "reason": "It is time to revisit this so it stays fresh."}
    if status in ("learning", "developing") and c["practice_items"]:
        return {"kind": "practice", "node": node_id, "reason": "Practise to build evidence at the target level."}
    if status == "verified":
        return {"kind": "next", "node": node_id, "reason": "Verified at the target level. Move on to what this unlocks."}
    if c["lessons"] or c["slides"]:
        return {"kind": "learn", "node": node_id, "reason": "Start with the notes and slides."}
    return {"kind": "none", "node": node_id, "reason": "Material for this concept is still being prepared."}


def node_summary(data: dict, n: KnowledgeNode, names: dict) -> dict:
    st = data["states"].get(n.external_id)
    status = st.status if st else "unknown"
    if status == "verified" and st.revision_due_at and st.revision_due_at <= datetime.now(UTC):
        status = "revision"  # display only: a spaced recall is due; the stored state stays verified
    out = {"id": n.external_id, "kind": n.kind, "name": n.name, "name_te": n.name_te, "parent": n.parent_external_id,
           "week": n.attrs.get("week"), "module": n.attrs.get("module"), "co": n.attrs.get("co"), "target_btl": n.attrs.get("btl")}
    if n.kind in LEARNABLE:
        ready = graph.readiness(data["edges"], status_map(data), n.external_id)
        c = counts(data, n.external_id)
        out |= {"status": status, "level": st.level if st else None, "evidence": st.evidence_count if st else 0,
                "unmet": ready["unmet"], "unassessed": ready["unassessed"], "assets": c, "material": material(c),
                "action": next_action(n.external_id, status, ready, c, data["methods"][n.external_id], names)}
    return out

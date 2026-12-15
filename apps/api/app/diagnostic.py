"""Deterministic diagnostic engine (policy diag-v1).

Confirmation probes for fresh prior mastery, screening of the target and its direct prerequisites, then targeted probes
that follow each demonstrated gap upstream until it reaches the earliest unsupported prerequisite. Missing evidence is
never treated as failure. A model never chooses probes or outcomes."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import graph, scoring
from app.models import Course, Item, KnowledgeEdge, KnowledgeNode, KnowledgeState, PriorEvidence, Response, TopicEquivalence

POLICY = "diag-v1"
MAX_ITEMS = 12
EXPIRY_DAYS = 365
SHOWN = ("developing", "verified")


def edges(db: Session, vid) -> list[dict]:
    return [{"source_id": s, "target_id": t, "type": ty} for s, t, ty in
            db.execute(select(KnowledgeEdge.source_id, KnowledgeEdge.target_id, KnowledgeEdge.type).where(KnowledgeEdge.version_id == vid))]


def prior_status(db: Session, user_id, course: Course, nodes: set[str], now: datetime) -> dict[str, dict]:
    """unknown (no record) | absent (record says not shown) | stale (mastered but expired) | claimed (fresh mastery, to confirm)."""
    days = int(((course.settings or {}).get("diagnostic") or {}).get("prior_expiry_days") or EXPIRY_DAYS)
    eq = {(e.course_code, e.topic): e.node_id for e in db.scalars(select(TopicEquivalence).where(
        TopicEquivalence.course_id == course.id, TopicEquivalence.approved.is_(True)))}
    out: dict[str, dict] = {}
    for r in db.scalars(select(PriorEvidence).where(PriorEvidence.user_id == user_id).order_by(PriorEvidence.observed_at)):
        node = eq.get((r.course_code, r.topic)) or (r.topic if r.course_code == course.code else None)
        if node not in nodes:
            continue  # no approved equivalence: ignored
        observed = r.observed_at if r.observed_at.tzinfo else r.observed_at.replace(tzinfo=UTC)
        status = "absent" if r.result != "mastered" else "stale" if now - observed > timedelta(days=days) else "claimed"
        out[node] = {"status": status, "course_code": r.course_code, "observed_at": observed.isoformat()}  # latest wins
    return out


def _candidates(db: Session, vid, node: str) -> list[Item]:
    from app.gaps import example_ids
    shown = example_ids(db, vid, node)
    return [i for i in db.scalars(select(Item).where(Item.version_id == vid, Item.status == "approved", Item.knowledge_ids.contains([node]),
                                                     Item.type.in_(scoring.auto_types()), Item.mode.in_(("practice", "both")))) if i.id not in shown]


def pick(db: Session, vid, node: str, exclude: set[str], seen: set[str]) -> Item | None:
    items = [i for i in _candidates(db, vid, node) if str(i.id) not in exclude]
    items.sort(key=lambda i: (str(i.id) in seen, i.difficulty, i.btl, i.external_id))
    return items[0] if items else None


def start(db: Session, user_id, course: Course, vid, target: str, return_to: dict | None) -> dict:
    e = edges(db, vid)
    chain = [target, *graph.ancestors(e, target)]
    now = datetime.now(UTC)
    prior = prior_status(db, user_id, course, set(chain), now)
    known = {s.node_id: s.status for s in db.scalars(select(KnowledgeState).where(
        KnowledgeState.user_id == user_id, KnowledgeState.version_id == vid, KnowledgeState.node_id.in_(chain)))}
    skipped = {n: "shown_in_course" for n in chain if known.get(n) in SHOWN}
    queue = [{"node": n, "purpose": "confirm"} for n in chain if n not in skipped and prior.get(n, {}).get("status") == "claimed"]
    for n in [target, *graph.prerequisites(e, target)]:
        if n not in skipped and all(q["node"] != n for q in queue):
            queue.append({"node": n, "purpose": "screen"})
    return {"policy": POLICY, "target": target, "return_to": return_to or {"node": target}, "chain": chain, "prior": prior,
            "skipped": skipped, "queue": queue, "results": {}, "asked": [], "current": None, "visited": []}


def advance(db: Session, st: dict, user_id, vid, seed: str) -> dict:
    """Move to the next probe. Nodes without approved auto-marked questions are recorded as unassessed, not failed."""
    seen = {str(i) for i in db.scalars(select(Response.item_id).where(Response.user_id == user_id, Response.version_id == vid))}
    st["current"] = None
    while st["queue"] and len(st["asked"]) < MAX_ITEMS:
        q = st["queue"].pop(0)
        it = pick(db, vid, q["node"], set(st["asked"]), seen)
        res = st["results"].setdefault(q["node"], {"purpose": q["purpose"], "answers": [], "outcome": None})
        if it is None:
            res["outcome"] = res["outcome"] or ("gap" if res["answers"] == [False] else "unassessed")
            if res["outcome"] == "gap":
                _trace(st, q["node"], db, vid)
            continue
        st["current"] = {"item_id": str(it.id), "node": q["node"], "purpose": q["purpose"], "params": scoring.pick_params(it, seed)}
        if q["node"] not in st["visited"]:
            st["visited"].append(q["node"])
        return st
    return st


def _trace(st: dict, node: str, db: Session, vid) -> None:
    """Follow a demonstrated gap upstream: probe its hard prerequisites next (depth first), once each."""
    planned = {q["node"] for q in st["queue"]} | set(st["results"]) | set(st["skipped"])
    ups = [p for p in graph.prerequisites(edges(db, vid), node) if p not in planned]
    st["queue"][:0] = [{"node": p, "purpose": "trace"} for p in ups]


def record(db: Session, st: dict, correct: bool | None, vid) -> None:
    cur = st["current"]
    node = cur["node"]
    res = st["results"][node]
    res["answers"].append(correct)
    st["asked"].append(cur["item_id"])
    a = [x for x in res["answers"] if x is not None]
    if correct is None:
        res["outcome"] = res["outcome"] or "pending"
    elif correct and len(a) == 1:
        res["outcome"] = "confirmed" if res["purpose"] == "confirm" else "correct"
    elif correct:
        res["outcome"] = "mixed"
    elif len(a) == 1:
        st["queue"].insert(0, {"node": node, "purpose": res["purpose"]})  # one slip is not a gap: ask once more
        res["outcome"] = None
    else:
        res["outcome"] = "mixed" if any(a) else "gap"
    if res["outcome"] == "gap":
        _trace(st, node, db, vid)


def depth(st: dict, e: list[dict], node: str) -> int:
    """Distance from the target along hard prerequisites (target = 0)."""
    frontier, seen, d = [st["target"]], {st["target"]}, 0
    while frontier:
        if node in frontier:
            return d
        frontier = [p for n in frontier for p in graph.prerequisites(e, n) if p not in seen and not seen.add(p)]
        d += 1
    return -1


def outcome(db: Session, st: dict, vid, names: dict) -> dict:
    """Plan from results: start at the earliest demonstrated gap, skip what was shown, return to the target."""
    e = edges(db, vid)
    res = {n: r["outcome"] or "unassessed" for n, r in st["results"].items()}
    gaps = [n for n, o in res.items() if o == "gap"]
    earliest = [g for g in gaps if not any(res.get(p) == "gap" for p in graph.prerequisites(e, g))]
    earliest.sort(key=lambda n: -depth(st, e, n))
    steps, t = [], st["target"]
    for g in earliest:
        nxt = [d for d in graph.dependents(e, g) if d in st["chain"]]
        steps.append({"node": g, "action": "support", "reason": f"You missed both questions on {names.get(g, g)}"
                      + (f", and {names.get(nxt[0], nxt[0])} builds on it." if nxt else ".")})
    for g in sorted((x for x in gaps if x not in earliest and x != t), key=lambda n: -depth(st, e, n)):
        steps.append({"node": g, "action": "learn", "reason": f"Revisit {names.get(g, g)} once the earlier gap is fixed."})
    to = res.get(t, "unassessed")
    if to in ("correct", "confirmed"):
        steps.append({"node": t, "action": "practice",
                      "reason": "You answered the check on this concept correctly. Skip the notes and practise at the target level."})
    elif to == "mixed":
        steps.append({"node": t, "action": "learn", "reason": "One right, one wrong: a short look at the notes, then practise."})
    else:
        steps.append({"node": t, "action": "learn", "reason": "Now return to the concept you came for." if gaps else "Start with the notes and slides."})
    skip = [{"node": n, "reason": "Shown in this check. No need to repeat the notes." if o in ("correct", "confirmed") else "Already shown in this course."}
            for n, o in [*res.items(), *((k, "known") for k in st["skipped"])] if o in ("correct", "confirmed", "known") and n != t]
    nodes = []
    for n in st["chain"]:
        prior = st["prior"].get(n, {}).get("status", "unknown")
        if prior == "claimed":
            prior = {"confirmed": "confirmed", "correct": "confirmed"}.get(res.get(n, ""), "not_confirmed" if res.get(n) in ("gap", "mixed") else "claimed")
        nodes.append({"id": n, "name": names.get(n, n), "result": "known" if n in st["skipped"] else res.get(n, "not_asked"), "prior": prior})
    return {"earliest_gap": earliest, "steps": steps, "skip": skip, "nodes": nodes, "return_to": st["return_to"], "policy": st["policy"]}


def names_for(db: Session, vid) -> dict:
    return dict(db.execute(select(KnowledgeNode.external_id, KnowledgeNode.name).where(KnowledgeNode.version_id == vid)).all())

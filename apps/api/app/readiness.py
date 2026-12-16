"""Prerequisite readiness before a course (policy readiness-v1). Deterministic: a model never decides any of it.

Each prerequisite subject (a cluster of foundation topics) gets one untimed check with two questions per topic. A topic
with both right is ready. Any other topic is studied the way a course topic is (notes, then the practice ladder) until the
rule engine shows it (developing or verified) on evidence given after the check. Until every subject is checked and every
weak topic is shown, course practice, quizzes, tests and vivas wait; notes stay open. A teacher can waive it for one
learner with a reason. Nothing here changes a mark."""
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Attempt, Blueprint, Course, Item, KnowledgeNode, KnowledgeState, Offering, Response, User

POLICY = "readiness-v1"
PER_TOPIC = 2
SHOWN = ("developing", "verified")
OTHER = "PRE"  # foundation topics outside any prerequisite subject


def subjects(db: Session, vid) -> list[dict]:
    """Prerequisite subjects with the topics that have enough approved practice questions to check."""
    nodes = list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.kind.in_(("cluster", "foundation")))
                            .order_by(KnowledgeNode.position)))
    found = {n.external_id for n in nodes if n.kind == "foundation"}
    have: Counter = Counter()
    for kids in db.scalars(select(Item.knowledge_ids).where(Item.version_id == vid, Item.status == "approved", Item.mode.in_(("practice", "both")))):
        have.update(k for k in kids if k in found)
    clusters = {n.external_id: n for n in nodes if n.kind == "cluster"}
    groups: dict[str, list] = {}
    for n in nodes:
        if n.kind == "foundation" and have[n.external_id] >= PER_TOPIC:
            groups.setdefault(n.parent_external_id if n.parent_external_id in clusters else OTHER, []).append({"node": n.external_id, "name": n.name})
    return [{"id": k, "name": clusters[k].name if k in clusters else "Prerequisites", "topics": v} for k, v in groups.items()]


def ensure(db: Session, vid, tenant_id, subs: list[dict]) -> dict[str, Blueprint]:
    """One untimed check per subject, kept in step with its topics."""
    have = {b.external_id: b for b in db.scalars(select(Blueprint).where(Blueprint.version_id == vid, Blueprint.kind == "readiness"))}
    out = {}
    for s in subs:
        cells = [{"knowledge_id": t["node"], "count": PER_TOPIC, "marks": PER_TOPIC} for t in s["topics"]]
        bp = have.get(f"READY-{s['id']}")
        if bp is None:
            bp = Blueprint(tenant_id=tenant_id, version_id=vid, external_id=f"READY-{s['id']}", kind="readiness", controlled=False,
                           duration_min=0, max_attempts=None, settings={"readiness": POLICY}, cells=[], total_marks=0)
            db.add(bp)
        if bp.cells != cells:
            bp.cells, bp.total_marks = cells, float(PER_TOPIC * len(cells))
        bp.title = f"Readiness check: {s['name']}"[:200]
        out[s["id"]] = bp
    db.flush()
    return out


def topic_result(right: int, asked: int) -> str:
    return "ready" if asked and right == asked else "weak" if right else "gap"


def rule(db: Session, off: Offering) -> dict:
    """Course setting: {"required": bool (default on), "subjects": [cluster ids] to check only those (default all)}."""
    return (db.get(Course, off.course_id).settings or {}).get("readiness") or {}


def state(db: Session, user_id, off: Offering, vid) -> dict:
    rl = rule(db, off)
    subs = [s for s in subjects(db, vid) if not rl.get("subjects") or s["id"] in rl["subjects"]]
    if not subs or not rl.get("required", True):
        return {"policy": POLICY, "state": "not_needed", "subjects": [], "waived": None, "knowledge_percent": None}
    bps = ensure(db, vid, off.tenant_id, subs)
    u = db.get(User, user_id)
    waived = ((u.preferences or {}).get("readiness_waived") or {}).get(str(off.id))
    nodes = [t["node"] for s in subs for t in s["topics"]]
    ks = {k.node_id: k.status for k in db.scalars(select(KnowledgeState).where(
        KnowledgeState.user_id == user_id, KnowledgeState.version_id == vid, KnowledgeState.node_id.in_(nodes)))}
    later = list(db.execute(select(Response.node_id, Response.attempt_id, Response.created_at).where(
        Response.user_id == user_id, Response.version_id == vid, Response.node_id.in_(nodes), Response.correct.is_(True))))
    out, right, asked = [], 0, 0
    for s in subs:
        bp = bps[s["id"]]
        atts = list(db.scalars(select(Attempt).where(Attempt.user_id == user_id, Attempt.blueprint_id == bp.id).order_by(Attempt.started_at.desc())))
        last = next((a for a in atts if a.status == "finished"), None)
        tally: dict[str, list[int]] = {}
        for d in ((last.state.get("result") or {}).get("items") or []) if last else []:
            t = tally.setdefault(d["node"], [0, 0])
            t[0], t[1] = t[0] + bool(d.get("correct")), t[1] + 1
        right, asked = right + sum(r for r, _ in tally.values()), asked + sum(n for _, n in tally.values())
        topics = []
        for t in s["topics"]:
            res = topic_result(*tally.get(t["node"], [0, 0])) if last else None
            practised = last is not None and any(n == t["node"] and a != last.id and at > last.finished_at for n, a, at in later)
            topics.append(t | {"result": res, "done": res == "ready" or (practised and ks.get(t["node"]) in SHOWN)})
        st = "not_taken" if last is None else "ready" if all(t["done"] for t in topics) else "prepare"
        out.append({"id": s["id"], "name": s["name"], "blueprint_id": str(bp.id), "questions": PER_TOPIC * len(topics), "state": st,
                    "in_progress": next((str(a.id) for a in atts if a.status == "in_progress"), None),
                    "percent": (last.state.get("result") or {}).get("percent") if last else None, "topics": topics})
    overall = "waived" if waived else "not_taken" if any(s["state"] == "not_taken" for s in out) else \
        "prepare" if any(s["state"] == "prepare" for s in out) else "ready"
    # share of prerequisite questions answered right across the checks taken so far
    return {"policy": POLICY, "state": overall, "subjects": out, "waived": waived, "knowledge_percent": round(100 * right / asked) if asked else None}


def blocks(st: dict) -> str | None:
    if st["state"] == "not_taken":
        left = [s["name"] for s in st["subjects"] if s["state"] == "not_taken"]
        return "Take the readiness check on your prerequisite subjects first: " + ", ".join(left) + "."
    if st["state"] == "prepare":
        left = [t["name"] for s in st["subjects"] for t in s["topics"] if not t["done"]]
        return "Finish the prerequisite topics the readiness check found first: " + ", ".join(left[:6]) + (" and more." if len(left) > 6 else ".")
    return None


def guard(db: Session, user_id, off: Offering, vid, nodes: list[str] | None = None) -> None:
    """Course practice, quizzes, tests and vivas wait for readiness. Work on prerequisite topics themselves never does."""
    if nodes and set(nodes) <= set(db.scalars(select(KnowledgeNode.external_id).where(
            KnowledgeNode.version_id == vid, KnowledgeNode.kind == "foundation", KnowledgeNode.external_id.in_(nodes)))):
        return
    st = state(db, user_id, off, vid)
    if msg := blocks(st):
        raise ApiError(409, "prerequisites_first", msg, details={"readiness": st["state"]})


def waive(db: Session, user: User, off: Offering, by, reason: str) -> None:
    pref = dict(user.preferences or {})
    pref["readiness_waived"] = {**(pref.get("readiness_waived") or {}), str(off.id): {"by": str(by), "at": datetime.now(UTC).isoformat(), "reason": reason}}
    user.preferences = pref


if __name__ == "__main__":
    assert topic_result(2, 2) == "ready" and topic_result(1, 2) == "weak" and topic_result(0, 2) == "gap" and topic_result(0, 0) == "gap"
    assert blocks({"state": "ready", "subjects": []}) is None and blocks({"state": "waived", "subjects": []}) is None
    st = {"state": "prepare", "subjects": [{"name": "S", "state": "prepare", "topics": [{"name": "Loops", "done": False}, {"name": "Lists", "done": True}]}]}
    assert blocks(st) == "Finish the prerequisite topics the readiness check found first: Loops."
    print("readiness policy ok")

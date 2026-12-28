"""One learner's record, from what they actually did: topic by topic, module by module, retakes and the reason for each, slips, their own flags, and
habits seen across every course they took. Rules only, no model, private to the learner. The tutor model gets a short teaching note built from it
(`tutor_note`), so a learner's later courses start from what earlier ones showed. It is read fresh each time, so it is always current and goes with the
learner's data if that is deleted."""
from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import diagnostic
from app.models import Attempt, Enrollment, KnowledgeNode, KnowledgeState, Response, TopicMark

RETAKE_KINDS = ("ladder", "diagnostic")  # a repeat of the topic exam or the starting check; extra practice rounds are counted apart
REASONS = {"not_ready": "I was not ready yet", "not_understood": "I did not understand the topic", "slipped": "I knew it but made slips",
           "time": "I ran out of time", "technical": "A technical problem", "better": "I wanted a better result", "other": "Something else",
           "not_given": "No reason given"}
HOW = {  # what a habit changes about how the tutor explains
    "not_understood": "explain from the basics, one idea at a time", "slipped": "stress checking each step", "time": "keep explanations short",
    "not_ready": "link back to what to read first",
}


def _slips(db: Session, user_id, vid, node: str | None = None) -> Counter:
    q = select(Response.tag, func.count()).where(Response.user_id == user_id, Response.correct.is_(False), Response.tag.is_not(None))
    if vid:
        q = q.where(Response.version_id == vid)
    if node:
        q = q.where(Response.node_id == node)
    return Counter({t: n for t, n in db.execute(q.group_by(Response.tag))})


def traits(db: Session, user_id) -> dict:
    """Habits across all of the learner's courses: why they retake, which slips recur, whether they keep asking for another example."""
    why, seen = Counter(), defaultdict(int)
    done = select(Attempt).where(Attempt.user_id == user_id, Attempt.status == "finished", Attempt.kind.in_(RETAKE_KINDS)).order_by(Attempt.started_at)
    for a in db.scalars(done):
        key = (a.offering_id, a.kind, a.target_node)
        seen[key] += 1
        if seen[key] > 1:
            why[(a.state.get("retake") or {}).get("reason", "not_given")] += 1
    examples = sum(1 for m in db.scalars(select(TopicMark.marks).where(TopicMark.user_id == user_id)) if "example" in m)
    courses = db.scalar(select(func.count()).select_from(Enrollment).where(Enrollment.user_id == user_id)) or 0
    return {"retake_reasons": dict(why), "slips": dict(_slips(db, user_id, None).most_common(5)), "asked_for_examples": examples, "courses": courses}


def snapshot(db: Session, user_id, vid) -> dict:
    """The learner's record in this release, by module and topic, with every retake and the reason given for it."""
    names = diagnostic.names_for(db, vid)
    q = select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.kind == "concept").order_by(KnowledgeNode.position)
    nodes = list(db.scalars(q))
    state = {s.node_id: s for s in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == user_id, KnowledgeState.version_id == vid))}
    flags = {m.node_id: m.marks for m in db.scalars(select(TopicMark).where(TopicMark.user_id == user_id, TopicMark.version_id == vid))}
    runs: dict[str, list[Attempt]] = defaultdict(list)
    rounds = Counter()
    done = select(Attempt).where(Attempt.user_id == user_id, Attempt.version_id == vid, Attempt.status == "finished").order_by(Attempt.started_at)
    for a in db.scalars(done):
        if a.kind in RETAKE_KINDS:
            runs[a.target_node].append(a)
        elif a.kind == "practice":
            rounds[a.target_node] += 1
    mods: dict[str, list[dict]] = {}
    for n in nodes:
        mod = str(n.attrs.get("module") or names.get(n.parent_external_id or "", "") or "Course")
        mod = f"Module {mod}" if mod.isdigit() else mod
        mine = runs[n.external_id]
        s = state.get(n.external_id)
        retakes = [{"attempt_id": str(a.id), "n": i + 1, "kind": a.kind, "at": a.started_at.isoformat(),
                    "reason": (a.state.get("retake") or {}).get("reason", "not_given"), "slips": (a.state.get("retake") or {}).get("slips", [])}
                   for i, a in enumerate(mine) if i > 0]
        mods.setdefault(mod, []).append({"node": n.external_id, "name": n.name, "status": s.status if s else "unknown", "attempts": len(mine),
                                              "practice_rounds": rounds[n.external_id], "retakes": retakes, "flags": flags.get(n.external_id, []),
                                              "slips": [t for t, _ in _slips(db, user_id, vid, n.external_id).most_common(3)]})
    modules = [{"name": m, "topics": ts, "verified": sum(t["status"] == "verified" for t in ts), "retakes": sum(len(t["retakes"]) for t in ts)}
               for m, ts in mods.items()]
    return {"modules": modules, "reasons": REASONS, "totals": {"topics": len(nodes), "verified": sum(m["verified"] for m in modules),
                                                              "retakes": sum(m["retakes"] for m in modules), "practice_rounds": sum(rounds.values())}}


def retake_info(db: Session, user_id, a: Attempt, reason: str | None) -> dict | None:
    """Set on a new attempt that repeats an earlier finished one: its number, the learner's stated reason, and the slips seen last time."""
    if a.kind not in RETAKE_KINDS:
        return None
    q = select(Attempt).where(Attempt.user_id == user_id, Attempt.offering_id == a.offering_id, Attempt.kind == a.kind, Attempt.target_node == a.target_node,
                              Attempt.status == "finished", Attempt.id != a.id).order_by(Attempt.started_at)
    prev = list(db.scalars(q))
    if not prev:
        return None
    wrong = select(Response.tag, func.count()).where(Response.attempt_id == prev[-1].id, Response.correct.is_(False), Response.tag.is_not(None))
    last = db.execute(wrong.group_by(Response.tag).order_by(func.count().desc()).limit(3)).all()
    return {"n": len(prev) + 1, "reason": reason if reason in REASONS else "not_given", "slips": [t for t, _ in last]}


def tutor_note(db: Session, user_id, vid, node: str) -> str:
    """A few facts that change how to teach this learner this topic; empty for a new learner. For the tutor model only: it must never say them aloud."""
    sn = snapshot(db, user_id, vid)
    t = next((t for m in sn["modules"] for t in m["topics"] if t["node"] == node), None)
    tr = traits(db, user_id)
    names, out = diagnostic.names_for(db, vid), []
    if t:
        if t["status"] in ("support", "developing"):
            out.append("This topic has been hard for the learner so far.")
        if t["retakes"]:
            r = t["retakes"][-1]
            out.append(f"They have retaken the topic exam {len(t['retakes'])} time(s); the stated reason: {REASONS[r['reason']].lower()}.")
        if t["slips"]:
            out.append("Recurring slips on this topic: " + ", ".join(t["slips"]) + ".")
        if "example" in t["flags"]:
            out.append("They asked for another example on this topic.")
    weak = {s.node_id for s in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == user_id, KnowledgeState.version_id == vid,
                                                                       KnowledgeState.status == "support"))}
    gaps = [names.get(g, g) for g in diagnostic.graph.prerequisites(diagnostic.edges(db, vid), node) if g in weak]
    if gaps:
        out.append("An earlier topic it builds on looks weak: " + ", ".join(gaps) + ". Recall it briefly first.")
    if tr["retake_reasons"]:
        top = max(tr["retake_reasons"], key=tr["retake_reasons"].get)
        if top in HOW:
            out.append(f"Across their courses they most often retake because of '{REASONS[top].lower()}': {HOW[top]}.")
    if tr["asked_for_examples"] >= 3:
        out.append("They often ask for examples: lead with a worked example.")
    return " ".join(out)[:600]

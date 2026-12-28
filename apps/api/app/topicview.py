"""Where a learner stands on one topic, and what to look at first (policy topicview-v1).

Everything here is fixed rules over the learner's own data: the flags they set, their scored answers, the practice ladder and the course's prerequisite
edges. A small local model may then put the same facts into plain words; it never picks the next step, never marks, never says mastered."""
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import mistakes, performance
from app.models import Attempt, Item, KnowledgeEdge, KnowledgeNode, Offering, Response, TopicMark

MARKS = ("read", "doubt", "example")
LABEL = {"strong": "Strong", "developing": "Building", "weak": "Needs work", "opened": "Opened, not practised", "not_started": "Not started"}
SAYS = {"read": "has read it", "doubt": "has a doubt", "example": "wants another example"}
FIRST = ("weak", "not_started", "opened")  # prerequisite states worth looking at first, in this order


def marks_of(db: Session, user_id, vid) -> dict[str, list[str]]:
    rows = db.scalars(select(TopicMark).where(TopicMark.user_id == user_id, TopicMark.version_id == vid))
    return {m.node_id: [x for x in MARKS if x in m.marks] for m in rows if m.marks}


def toggle(db: Session, tenant_id, user_id, vid, node: str, mark: str, on: bool, now) -> list[str]:
    row = db.scalar(select(TopicMark).where(TopicMark.user_id == user_id, TopicMark.version_id == vid, TopicMark.node_id == node))
    if row is None:
        row = TopicMark(tenant_id=tenant_id, user_id=user_id, version_id=vid, node_id=node, marks=[])
        db.add(row)
    row.marks = [x for x in MARKS if (x in row.marks and x != mark) or (x == mark and on)]
    row.updated_at = now
    return row.marks


def states(db: Session, off: Offering, vid, user_id) -> dict[str, dict]:
    """Practice state per topic for this learner (same rules as the home page)."""
    rows, names = performance.practice_rows(db, off.id, {vid}, [user_id])
    return {t["node"]: t for t in performance.build({user_id: ""}, rows, names)["learners"][0]["topics"]}


def facts(db: Session, off: Offering, vid, user_id, node: str) -> dict:
    names = {n.external_id: n.name for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == vid))}
    st = states(db, off, vid, user_id)
    mine = st.get(node, {})
    rows = db.execute(select(Response.correct, func.count()).join(Attempt, Attempt.id == Response.attempt_id)
                      .where(Response.user_id == user_id, Response.version_id == vid, Response.node_id == node, Response.repeat.is_(False),
                             Response.correct.is_not(None), Attempt.kind != "exam").group_by(Response.correct)).all()
    right, wrong = (next((n for c, n in rows if c is flag), 0) for flag in (True, False))
    need = [s for (s,) in db.execute(select(KnowledgeEdge.source_id).where(KnowledgeEdge.version_id == vid, KnowledgeEdge.target_id == node,
                                                                           KnowledgeEdge.type == "requires", KnowledgeEdge.status == "approved"))]
    prereq = [{"node": s, "name": names.get(s, s), "state": st.get(s, {}).get("status", "not_started")} for s in dict.fromkeys(need)]
    state = mine.get("status", "not_started")
    first = sorted((p for p in prereq if p["state"] in FIRST), key=lambda p: FIRST.index(p["state"])) if state in ("weak", "not_started", "opened") else []
    return {"node": node, "name": names.get(node, node), "state": state, "label": LABEL.get(state, state), "passed": mine.get("passed", 0),
            "right": right, "wrong": wrong, "marks": marks_of(db, user_id, vid).get(node, []), "prerequisites": prereq, "look_first": first}


def backed(summary: str, spans: list[dict]) -> bool:
    """The description may only name topics the facts name, and must be made of the facts' words: no invented prerequisite, no memory."""
    from app import doubts
    text = " ".join(s["text"] for s in spans)
    quoted = re.findall(r"['\"“‘]([^'\"”’]{3,80})['\"”’]", summary)
    words = r"\b(should|need|needs|must|try|understand\w*|mastered|master|ability|effort|lazy|smart|covered|concern\w*)\b"
    judging = {w.lower() for w in re.findall(words, summary, re.I)}
    return all(q.lower() in text.lower() for q in quoted) and not (judging - set(re.findall(r"[a-z]+", text.lower()))) and doubts.grounded(summary, [text])


def lines(db: Session, vid, user_id, f: dict) -> list[dict]:
    """The facts as numbered evidence lines for the small model (no name or id of the learner)."""
    out = [{"id": "t1", "text": f"Topic: {f['name']}. Practice state: {f['label']}. Ladder levels passed: {f['passed']}."},
           {"id": "t2", "text": f"Scored answers on this topic: {f['right']} right, {f['wrong']} wrong."},
           {"id": "t3", "text": "The learner's own flags: " + (", ".join(SAYS[m] for m in f["marks"]) or "none") + "."}]
    for i, p in enumerate(f["prerequisites"], 1):
        out.append({"id": f"p{i}", "text": f"Prerequisite topic '{p['name']}': {LABEL.get(p['state'], p['state'])}."})
    if not f["prerequisites"]:
        out.append({"id": "p0", "text": "This topic has no required earlier topics."})
    names, slips = mistakes.lookups(db, vid)
    rows = db.execute(select(Response, Item).join(Item, Item.id == Response.item_id).join(Attempt, Attempt.id == Response.attempt_id)
                      .where(Response.user_id == user_id, Response.version_id == vid, Response.node_id == f["node"], Response.correct.is_(False),
                             Response.repeat.is_(False), Attempt.kind != "exam").order_by(Response.created_at.desc()).limit(3)).all()
    out += [{"id": f"a{i}", "text": mistakes.fact(r, it, names, slips, i)["text"]} for i, (r, it) in enumerate(rows, 1)]
    return out

"""What a learner keeps getting wrong, read from their own wrong answers (policy mistakes-v1).

The facts (question, what they answered, the right answer, the known slip) are assembled from the database. A small local model may then describe
the recurring patterns in plain words, citing the answers it read; fixed rules always give the same facts without a model. It describes answers,
never the person: no marks, no mastery or ability judgement, no misconduct, no feelings, nothing sent to a teacher. Timed-test answers are left out."""
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Asset, Attempt, Item, KnowledgeNode, Response

MIN_WRONG = 3  # fewer wrong answers than this and there is no pattern to describe


def _show(item: Item, v) -> str:
    opts = item.stem.get("options") or []
    vs = v if isinstance(v, list) else [v]
    if opts and all(isinstance(x, int) and 0 <= x < len(opts) for x in vs):
        return "; ".join(str(opts[x]) for x in vs)
    return "; ".join(str(x) for x in vs)


def fact(r: Response, it: Item, names: dict, slips: dict, i: int) -> dict:
    """One answer as a short fact line {id, text, tag, node}. Carries no name or id of the learner."""
    sc = it.scoring or {}
    right = sc.get("key", sc.get("answer"))
    parts = [f"Topic: {names.get(r.node_id, r.node_id)}.", f"Question: {it.stem.get('text', '')}",
             f"Learner answered: {_show(it, (r.answer or {}).get('value'))}."]
    if right is not None:
        parts.append(f"Right answer: {_show(it, right)}.")
    if sc.get("solution"):
        parts.append(f"Why: {sc['solution']}")
    if r.tag and slips.get(r.tag):
        parts.append(f"Known slip: {slips[r.tag]}.")
    return {"id": f"a{i}", "text": " ".join(parts)[:900], "tag": r.tag, "node": r.node_id, "why": sc.get("solution") or ""}


def lookups(db: Session, vid) -> tuple[dict, dict]:
    names = {n.external_id: n.name for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == vid))}
    slips = {a.content.get("id"): a.content.get("text") for a in db.scalars(select(Asset).where(Asset.version_id == vid, Asset.kind == "misconception"))}
    return names, slips


def evidence(db: Session, vid, user_id, limit: int = 10) -> list[dict]:
    """The learner's latest new wrong answers as short fact lines {id, text, tag, node}."""
    rows = db.execute(select(Response, Item).join(Item, Item.id == Response.item_id).join(Attempt, Attempt.id == Response.attempt_id)
                      .where(Response.version_id == vid, Response.user_id == user_id, Response.correct.is_(False), Response.repeat.is_(False),
                             Attempt.kind != "exam").order_by(Response.created_at.desc()).limit(limit)).all()
    names, slips = lookups(db, vid)
    return [fact(r, it, names, slips, i) for i, (r, it) in enumerate(rows, 1)]


def rules(ev: list[dict], slips: dict) -> list[dict]:
    """The same facts without a model: slips counted, most common first."""
    c = Counter(e["tag"] for e in ev if e["tag"])
    return [{"slip": slips.get(t) or t.replace("_", " ").replace("-", " ").capitalize(), "count": n} for t, n in c.most_common(3)]

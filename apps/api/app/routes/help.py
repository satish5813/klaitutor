"""Step 18: "I didn't understand" and method feedback. Suggestions come from the deterministic policy."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules
from app.diagnostic import names_for
from app.db import get_db
from app.errors import ApiError
from app.models import Asset, Attempt, Item, MethodFeedback
from app.routes.study import _node, learner_version
from app.security import Principal, current_principal, load_offering

router = APIRouter(tags=["adaptive"])
WHY = {
    "row_simulation": "Matching the rows yourself shows exactly which rows a join keeps, drops or repeats.",
    "count_table": "Filling a small count table makes the right denominator visible.",
    "trace": "Watching each step shows where the result changes.",
    "flashcards": "Short cards fix the key words before you apply them.",
    "case": "A realistic case shows why it matters and where it goes wrong.",
    "story": "A short story gives the idea a memorable shape.",
    "mindmap": "A map shows how the pieces connect.",
    "whiteboard": "A worked whiteboard walks through the fix line by line.",
    "roleplay": "Explaining it to someone else shows what you really know.",
    "application_sim": "Building the real output on sample data is the closest thing to the job.",
    "printable": "A one-page summary you can keep beside you.",
}


class HelpIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(max_length=80)
    format: str | None = Field(None, max_length=60)


class FeedbackIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(max_length=80)
    method: str = Field(max_length=40)
    outcome: str = Field(pattern="^(opened|helped|not_helped|dismissed)$")
    decision_id: uuid.UUID | None = None


def controlled_in_progress(db: Session, user_id, offering_id) -> bool:
    return db.scalar(select(Attempt.id).where(Attempt.user_id == user_id, Attempt.offering_id == offering_id, Attempt.kind == "exam",
                                              Attempt.status == "in_progress")) is not None


def suggestion(db: Session, vid, node: str, out: dict, tags: list[str]) -> dict:
    """Turn a policy output into the dialog: exact reason, primary option, alternatives, quick options and stay."""
    assets = list(db.scalars(select(Asset).where(Asset.version_id == vid, Asset.node_id == node, Asset.status == "approved")))
    alts = {a.method: a for a in assets if a.kind == "alternative" and a.method != "mindmap"}  # no maps for learners
    misc = {a.content.get("id"): a.content.get("text") for a in assets if a.kind == "misconception"}
    lessons = {(a.level, a.language): a for a in assets if a.kind == "lesson"}
    primary = alts.get(out.get("method") or "")
    pattern = next((misc[t] for t in tags if t in misc), None)

    def opt(a):
        return {"method": a.method, "title": a.content.get("title", a.method), "duration_min": a.content.get("duration_min"), "asset_id": str(a.id)}
    skip = {out.get("method"), *out.get("avoid", [])}
    others = [opt(a) for m, a in sorted(alts.items()) if m not in skip][:3]
    reason = " ".join(x for x in [
        f"Your recent answers look like this common slip: {pattern.rstrip('.')}." if pattern else None,
        {"help_requested": "You asked for another way in.", "two_errors": "Two misses in a row on this idea.",
         "three_errors": "Three misses in a row usually point to an earlier idea, so a quick check on it comes next.",
         "prerequisite_gap": "Your answers show a gap in something this builds on; fixing that first will make this easier.",
         "repeated_remediation": "Two different approaches have not settled it yet. Your teacher can help; practice stays open."}.get(out["reason"]),
        WHY.get(primary.method) if primary else None,
        f"It takes about {primary.content.get('duration_min')} minutes." if primary and primary.content.get("duration_min") else None,
    ] if x)
    has_items = db.scalar(select(Item.id).where(Item.version_id == vid, Item.knowledge_ids.contains([node]), Item.status == "approved",
                                                Item.mode.in_(("practice", "both")))) is not None
    std = lessons.get(("standard", "en"))
    has_te = any(lang == "te" for _, lang in lessons)
    has_example = bool(std and std.content.get("worked_example"))
    simpler = ("foundation", "en") in lessons
    quick = [{"key": k, "available": ok, "reason": None if ok else why} for k, ok, why in [
        ("simpler", simpler, "No simpler notes yet"), ("example", has_example, "No worked example yet"),
        ("telugu", has_te, "Telugu notes are not approved yet"), ("slower", True, None), ("doubt", True, None),
        ("check", has_items, "No practice questions yet")]]
    target_name = names_for(db, vid).get(out.get("target") or node)
    return {"node": node, "target_name": target_name, "action": out["action"], "reason_code": out["reason"],
            "reason": reason or "Here are other ways to learn this.",
            "primary": opt(primary) if primary else None, "alternatives": others, "quick": quick, "decision_id": out.get("decision_id"),
            "target": out.get("target"), "stay": True}


@router.post("/me/help")
def help_me(body: HelpIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    if load_offering(db, p, body.offering_id)[1] is None:
        raise ApiError(403, "learners_only", "Only enrolled learners get tutoring suggestions")
    off, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    if controlled_in_progress(db, p.id, off.id):
        return {"hold": True, "reason": "Help is paused while a controlled test is open. It will be back after you submit."}
    out = rules.evaluate(db, p.tenant_id, p.id, vid, body.node_id, now=datetime.now(UTC), help=True)
    inp, _ = rules.gather(db, p.id, vid, body.node_id, now=datetime.now(UTC))
    out["avoid"] = [inp["last_method"], *inp["unhelpful_methods"]]
    db.commit()
    return {"hold": False} | suggestion(db, vid, body.node_id, out, inp["recent_tags"])


@router.post("/me/method-feedback")
def method_feedback(body: FeedbackIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    if load_offering(db, p, body.offering_id)[1] is None:
        raise ApiError(403, "learners_only", "Only enrolled learners give method feedback")
    _, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    ok = db.scalar(select(Asset.id).where(Asset.version_id == vid, Asset.node_id == body.node_id, Asset.kind == "alternative",
                                          Asset.method == body.method, Asset.status == "approved"))
    if ok is None and body.method not in ("simpler", "example", "telugu", "slower", "doubt", "check"):
        raise ApiError(422, "unknown_method", "That way of learning is not available for this concept")
    db.add(MethodFeedback(tenant_id=p.tenant_id, user_id=p.id, version_id=vid, node_id=body.node_id, method=body.method, outcome=body.outcome,
                          decision_id=body.decision_id, created_at=datetime.now(UTC)))
    db.commit()
    return {"saved": True}

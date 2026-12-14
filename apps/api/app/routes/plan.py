"""Step 17: the learner's plan and decisions. Decisions come only from the deterministic policy."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app import policy, rules
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Attempt, Blueprint, Decision, Item, KnowledgeState, Response
from app.routes.attempts import _mine
from app.routes.study import _node, learner_version
from app.security import Principal, current_principal

router = APIRouter(tags=["plan"])


def academic(db: Session, a: Attempt, responses: list[Response]) -> dict | None:
    """Course marks from the approved blueprint only; practice and diagnostics carry no marks."""
    if not a.blueprint_id:
        return None
    bp = db.get(Blueprint, a.blueprint_id)
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_([r.item_id for r in responses])))}
    form = {f["item_id"]: f.get("marks") for f in (a.state or {}).get("form", [])}  # blueprint cell marks, when the form set them

    def mk(r):
        m = form.get(str(r.item_id))
        return items[r.item_id].marks if m is None else m
    got = round(sum(mk(r) for r in responses if r.correct), 2)
    pending = round(sum(mk(r) for r in responses if r.correct is None), 2)
    total = bp.total_marks or sum(i.marks for i in items.values())
    pct = round(100 * got / total, 2) if total else 0
    pass_pct = float((bp.settings or {}).get("pass_pct", 40))
    return {"marks": got, "total": total, "pending_marks": pending, "percent": pct, "pass_pct": pass_pct,
            "result": "pending" if pending else "pass" if pct >= pass_pct else "fail"}


def outcomes(db: Session, responses: list[Response]) -> dict:
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_([r.item_id for r in responses])))}
    out: dict[str, dict] = {}
    for r in responses:
        co = items[r.item_id].co_code
        if co and r.correct is not None:
            o = out.setdefault(co, {"evidence": 0, "correct": 0})
            o["evidence"] += 1
            o["correct"] += int(r.correct)
    return out


def evaluate_attempt(db: Session, a: Attempt) -> dict:
    """Run the rule engine once per finished attempt; the same evidence is never counted twice."""
    exam = a.kind == "exam" and not (a.state or {}).get("released")
    if a.state.get("evaluation") or (exam and a.state.get("held")):
        return a.state.get("evaluation") or a.state["held"]
    responses = list(db.scalars(select(Response).where(Response.attempt_id == a.id)))
    now = datetime.now(UTC)
    nodes = list(dict.fromkeys(r.node_id for r in responses))
    per = [rules.evaluate(db, a.tenant_id, a.user_id, a.version_id, n, now=now, exam_mode=exam, return_node=a.target_node) for n in nodes]
    result = {"attempt_id": str(a.id), "policy": policy.VERSION, "academic": academic(db, a, responses), "outcomes": outcomes(db, responses),
              "nodes": [{"node": x["node"], "mastery": x["mastery"], "action": x["action"], "reason": x["reason"], "target": x["target"],
                         "method": x["method"], "asset_id": x.get("asset_id"), "decision_id": x["decision_id"], "review_at": x["review_at"]} for x in per]}
    # an exam held for release is evaluated again, once, when results are released
    a.state = {**a.state, ("held" if exam else "evaluation"): result}
    flag_modified(a, "state")
    return result


@router.post("/attempts/{attempt_id}/evaluate")
def evaluate(attempt_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _mine(db, p, attempt_id)
    if a.status != "finished":
        raise ApiError(409, "attempt_open", "Finish the attempt before it is evaluated")
    result = evaluate_attempt(db, a)
    db.commit()
    return result


@router.get("/me/plan")
def my_plan(offering_id: uuid.UUID, node: str | None = None, help: bool = False, db: Session = Depends(get_db),
            p: Principal = Depends(current_principal)):
    """Next action for one concept (readiness enforced here, on the server) plus what is due and what needs support."""
    off, vid = learner_version(db, p, offering_id)
    now = datetime.now(UTC)
    if node is None:
        last = db.scalar(select(Attempt).where(Attempt.user_id == p.id, Attempt.version_id == vid).order_by(Attempt.updated_at.desc()))
        node = last.target_node if last and last.target_node else None
    states = list(db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == p.id, KnowledgeState.version_id == vid)))
    out = {"offering_id": str(off.id), "policy": policy.VERSION, "goal": node,
           "due": [s.node_id for s in states if s.status == "verified" and s.revision_due_at and s.revision_due_at <= now],
           "support": [s.node_id for s in states if s.status == "support"], "next": None}
    if node:
        _node(db, vid, node)
        out["next"] = rules.evaluate(db, p.tenant_id, p.id, vid, node, now=now, persist=False, help=help)
    recent = db.scalars(select(Decision).where(Decision.user_id == p.id, Decision.version_id == vid).order_by(Decision.created_at.desc()).limit(10))
    out["recent"] = [{"id": str(d.id), "node": d.node_id, "action": d.action, "reason": d.reason_code, "policy": d.policy_version,
                      "at": d.created_at.isoformat()} for d in recent]
    return out


@router.get("/me/decisions/{decision_id}")
def my_decision(decision_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    d = db.get(Decision, decision_id)
    if d is None or d.user_id != p.id or d.tenant_id != p.tenant_id:
        raise not_found("decision")
    replay = None
    if d.policy_version == policy.VERSION:
        again = policy.decide(d.snapshot["input"])
        stored = {k: v for k, v in d.snapshot["output"].items() if k in again}
        replay = {"matches": again == stored, "output": again}
    elif d.policy_version.startswith("diag-"):
        again = rules.DIAG_STATUS.get(d.snapshot.get("result"))
        replay = {"matches": again == d.snapshot["status"], "output": {"status": again}} if "status" in d.snapshot else None
    return {"id": str(d.id), "node": d.node_id, "action": d.action, "reason": d.reason_code, "policy": d.policy_version, "evidence_ids": d.evidence_ids,
            "target": d.target_node, "return_node": d.return_node, "asset_id": str(d.asset_id) if d.asset_id else None,
            "review_at": d.review_at.isoformat() if d.review_at else None, "snapshot": d.snapshot, "replay": replay, "at": d.created_at.isoformat()}

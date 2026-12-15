"""Step 24: spaced recall and learning history. Recalls are formative evidence; official marks are never read or written here."""
import hashlib
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app import diagnostic, gaps, retention, rules, scoring
from app.config import settings
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Attempt, Course, CourseVersion, Enrollment, Item, LearnerPosition, MethodFeedback, Offering, Reminder, Response, ReviewSchedule
from app.routes.attempts import _hint
from app.routes.help import controlled_in_progress
from app.routes.study import learner_version
from app.security import Principal, current_principal

router = APIRouter(tags=["recall"])


class CompleteIn(BaseModel):
    answer: dict


def _now() -> datetime:
    return datetime.now(UTC)


def _pick(db: Session, s: ReviewSchedule) -> dict | None:
    """Prefer a question not answered before, then a new context, so a recall shows memory rather than a remembered answer."""
    items = list(db.scalars(select(Item).where(Item.version_id == s.version_id, Item.status == "approved", Item.mode.in_(("practice", "both")),
                                              Item.type.in_(scoring.auto_types()), Item.knowledge_ids.contains([s.node_id]))))
    shown = gaps.example_ids(db, s.version_id, s.node_id)
    items = [i for i in items if i.id not in shown]
    if not items:
        return None
    seen = {r.item_id: r.context for r in db.scalars(select(Response).where(Response.user_id == s.user_id, Response.node_id == s.node_id))}
    contexts = set(seen.values())
    salt = f"{s.id}:{s.due_at.isoformat()}"
    it = min(items, key=lambda i: (i.id in seen, i.context in contexts and not i.is_transfer, hashlib.sha256(f"{salt}:{i.id}".encode()).hexdigest()))
    return {"item_id": str(it.id), "params": scoring.pick_params(it, salt), "hints": 0, "repeat": it.id in seen}


def _row(db: Session, s: ReviewSchedule, now: datetime, names: dict, ivs) -> dict:
    due = s.due_at <= now
    if due and (s.pending is None or s.pending.get("for") != s.due_at.isoformat()):
        p = _pick(db, s)
        s.pending = p | {"for": s.due_at.isoformat()} if p else None
    out = {"id": str(s.id), "node": s.node_id, "name": names.get(s.node_id, s.node_id), "due_at": s.due_at.isoformat(), "due": due,
           "overdue_days": retention.overdue_days(s.due_at, now), "stage": s.stage, "interval_days": ivs[s.stage], "last": s.history[-1] if s.history else None}
    if due and s.pending:
        it = db.get(Item, uuid.UUID(s.pending["item_id"]))
        out["question"] = scoring.present(it, s.pending["params"]) | {"hints_used": s.pending.get("hints", 0)}
    return out


@router.get("/me/due")
def due(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    now, names, ivs = _now(), diagnostic.names_for(db, vid), retention.intervals(db.get(Course, off.course_id))
    rows = [_row(db, s, now, names, ivs) for s in db.scalars(select(ReviewSchedule).where(ReviewSchedule.user_id == p.id, ReviewSchedule.version_id == vid)
                                                         .order_by(ReviewSchedule.due_at))]
    unseen = len(list(db.scalars(select(Reminder.id).join(ReviewSchedule, ReviewSchedule.id == Reminder.schedule_id)
                                 .where(Reminder.user_id == p.id, Reminder.seen_at.is_(None), ReviewSchedule.version_id == vid))))
    db.commit()
    return {"now": now.isoformat(), "timezone": settings.display_tz, "intervals": list(ivs), "paused": controlled_in_progress(db, p.id, off.id),
            "due": [r for r in rows if r["due"]], "upcoming": [r for r in rows if not r["due"]], "reminders": unseen,
            "note": "A missed review simply stays overdue. It is never marked as zero and never changes your marks."}


def _mine(db: Session, p: Principal, sid) -> ReviewSchedule:
    s = db.get(ReviewSchedule, sid, with_for_update=True)
    if s is None or s.user_id != p.id:
        raise not_found("review")
    return s


def _open(s: ReviewSchedule, now: datetime) -> dict:
    if s.due_at > now or not s.pending or s.pending.get("for") != s.due_at.isoformat():
        raise ApiError(409, "not_due", "This review is not due yet")
    return s.pending


@router.post("/review/{schedule_id}/hint")
def hint(schedule_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Hints are welcome. A hinted recall keeps the interval instead of lengthening it."""
    s = _mine(db, p, schedule_id)
    pend = _open(s, _now())
    pend["hints"] = pend.get("hints", 0) + 1
    s.pending = dict(pend)
    flag_modified(s, "pending")
    db.commit()
    return {"hint": _hint(db, db.get(Item, uuid.UUID(pend["item_id"])), None, pend["hints"]), "hints_used": pend["hints"]}


@router.post("/review/{schedule_id}/complete")
def complete(schedule_id: uuid.UUID, body: CompleteIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _mine(db, p, schedule_id)
    now = _now()
    pend = _open(s, now)
    v = db.get(CourseVersion, s.version_id)
    off = db.scalar(select(Offering).join(Enrollment, Enrollment.offering_id == Offering.id)
                    .where(Enrollment.user_id == p.id, Enrollment.status == "active", Offering.course_id == v.course_id))
    if off is None:
        raise not_found("review")
    if controlled_in_progress(db, p.id, off.id):
        raise ApiError(423, "help_paused", "Finish your open test first")
    if len(str(body.answer)) > 4000:
        raise ApiError(422, "answer_too_long", "Answer is too long")
    it = db.get(Item, uuid.UUID(pend["item_id"]))
    sc = scoring.score(it, body.answer, pend["params"])
    correct, hinted = bool(sc["correct"]), pend.get("hints", 0) > 0
    a = Attempt(tenant_id=s.tenant_id, user_id=p.id, offering_id=off.id, version_id=s.version_id, kind="review", target_node=s.node_id, status="finished",
                state={"schedule": str(s.id), "stage": s.stage}, started_at=now, updated_at=now, finished_at=now)
    db.add(a)
    db.flush()
    db.add(Response(tenant_id=s.tenant_id, attempt_id=a.id, user_id=p.id, version_id=s.version_id, item_id=it.id, item_revision=it.revision, node_id=s.node_id,
                    answer=body.answer, params=pend["params"], correct=correct, tag=sc.get("tag"), hinted=hinted, repeat=pend.get("repeat", False),
                    btl=it.btl, is_transfer=it.is_transfer, context=it.context, created_at=now))
    ivs = retention.intervals(db.get(Course, v.course_id))
    before, s.stage = s.stage, retention.next_stage(s.stage, correct, hinted, len(ivs))
    s.due_at, s.pending, s.updated_at = retention.local_due(now, ivs[s.stage]), None, now
    s.history = [*s.history, {"at": now.isoformat(), "correct": correct, "hinted": hinted, "from": before, "to": s.stage}][-50:]
    db.execute(update(Reminder).where(Reminder.schedule_id == s.id, Reminder.seen_at.is_(None)).values(seen_at=now))
    db.flush()
    decision = rules.evaluate(db, s.tenant_id, p.id, s.version_id, s.node_id, now=now, recall_failed=not correct)  # this concept only
    a.state = {**a.state, "decision": decision.get("decision_id"), "action": decision["action"]}
    db.commit()
    return {"correct": correct, "hinted": hinted, "solution": (it.scoring or {}).get("solution"), "stage": s.stage, "interval_days": ivs[s.stage],
            "next_due_at": s.due_at.isoformat(), "next": {"action": decision["action"], "reason": decision["reason"], "method": decision.get("method"),
                                                          "asset_id": decision.get("asset_id")},
            "message": ("Well remembered. The next review is further away." if correct and not hinted else
                        "Remembered with a hint. The next review stays at the same distance." if correct else
                        "Worth another look. This concept is reopened for support and the next review comes sooner. Your marks do not change.")}


@router.get("/me/learning-gain")
def learning_gain(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Pre/post on comparable questions (same node and thinking level, different question), with hints, new contexts and methods."""
    _, vid = learner_version(db, p, offering_id)
    names = diagnostic.names_for(db, vid)
    rs = list(db.scalars(select(Response).where(Response.user_id == p.id, Response.version_id == vid, Response.correct.is_not(None))
                         .order_by(Response.created_at)))
    kinds = dict(db.execute(select(Attempt.id, Attempt.kind).where(Attempt.id.in_({r.attempt_id for r in rs}))).all()) if rs else {}
    methods: dict[str, set] = {}
    for x in db.scalars(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid)):
        if x.format != "map":
            methods.setdefault(x.node_id, set()).add(x.format.split(":")[0])
    for x in db.scalars(select(MethodFeedback).where(MethodFeedback.user_id == p.id, MethodFeedback.version_id == vid)):
        methods.setdefault(x.node_id, set()).add(x.method)
    out = []
    for node in dict.fromkeys(r.node_id for r in rs):
        mine = [r for r in rs if r.node_id == node]
        pre, post = {}, {}
        for r in mine:
            pre.setdefault(r.btl, r)
        for r in mine:
            if r is not pre[r.btl] and r.item_id != pre[r.btl].item_id and not r.repeat:
                post[r.btl] = r
        pairs = sorted(set(pre) & set(post))
        first_contexts = {pre[b].context for b in pre}
        newc = [r for r in mine if r.is_transfer or r.context not in first_contexts]
        gain = round(100 * (sum(post[b].correct for b in pairs) - sum(pre[b].correct for b in pairs)) / len(pairs)) if pairs else None
        out.append({"node": node, "name": names.get(node, node), "comparable_pairs": len(pairs), "gain_points": gain,
                    "pre_correct": sum(pre[b].correct for b in pairs), "post_correct": sum(post[b].correct for b in pairs),
                    "post_unaided": sum(post[b].correct and not post[b].hinted for b in pairs),
                    "new_context": {"answered": len(newc), "correct": sum(r.correct for r in newc)},
                    "hinted_share": round(100 * sum(r.hinted for r in mine) / len(mine)),
                    "recalls": {"done": sum(kinds.get(r.attempt_id) == "review" for r in mine),
                                "kept": sum(kinds.get(r.attempt_id) == "review" and r.correct and not r.hinted for r in mine)},
                    "methods": sorted(methods.get(node, set()))})
    return {"nodes": out, "note": "Gain compares your first and latest answers at the same thinking level on different questions. It is coaching "
                                  "information, not a mark."}

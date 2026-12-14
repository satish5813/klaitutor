"""Step 16: diagnostics on the shared attempts API (practice and exams join in step 20)."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app import diagnostic, rules, scoring
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Attempt, Course, Item, KnowledgeState, Response
from app.routes.study import _node, learner_version
from app.security import load_offering
from app.security import Principal, current_principal

router = APIRouter(tags=["diagnostics"])
PURPOSE = {"confirm": "Confirming something you learned before", "screen": "Checking where to start", "trace": "Checking a building block",
           "practice": "Practice"}


class StartIn(BaseModel):
    offering_id: uuid.UUID
    kind: str = Field("diagnostic", pattern="^(diagnostic|practice)$")
    node_id: str = Field(max_length=80)
    return_to: dict | None = None
    override: bool = False  # practise despite a prerequisite gap (the learner's choice)


class AnswerIn(BaseModel):
    item_id: uuid.UUID
    answer: dict


def _mine(db: Session, p: Principal, attempt_id: uuid.UUID) -> Attempt:
    a = db.get(Attempt, attempt_id)
    if a is None or a.user_id != p.id or a.tenant_id != p.tenant_id:
        raise not_found("attempt")
    return a


def _out(db: Session, a: Attempt) -> dict:
    st = a.state
    cur = st.get("current")
    q = None
    if cur and a.status == "in_progress":
        it = db.get(Item, uuid.UUID(cur["item_id"]))
        q = scoring.present(it, cur.get("params")) | {"node": cur["node"], "purpose": PURPOSE[cur["purpose"]]}
    names = diagnostic.names_for(db, a.version_id)
    return {"id": str(a.id), "kind": a.kind, "status": a.status, "offering_id": str(a.offering_id), "target": a.target_node,
            "target_name": names.get(a.target_node), "return_to": st.get("return_to"),
            "progress": {"answered": len(st.get("asked", [])), "max": diagnostic.MAX_ITEMS if a.kind == "diagnostic" else None}, "question": q,
            "result": st.get("result"), "started_at": a.started_at.isoformat()}


@router.get("/diagnostic")
def overview(offering_id: uuid.UUID, node: str, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    _node(db, vid, node)
    course = db.get(Course, off.course_id)
    e = diagnostic.edges(db, vid)
    chain = [node, *diagnostic.graph.ancestors(e, node)]
    prior = diagnostic.prior_status(db, p.id, course, set(chain), datetime.now(UTC))
    names = diagnostic.names_for(db, vid)
    open_ = db.scalar(select(Attempt).where(Attempt.user_id == p.id, Attempt.version_id == vid, Attempt.kind == "diagnostic",
                                            Attempt.target_node == node, Attempt.status == "in_progress"))
    last = db.scalar(select(Attempt).where(Attempt.user_id == p.id, Attempt.version_id == vid, Attempt.kind == "diagnostic",
                                           Attempt.target_node == node, Attempt.status == "finished").order_by(Attempt.finished_at.desc()))
    return {"target": node, "name": names.get(node), "chain": [{"id": n, "name": names.get(n, n), "prior": prior.get(n, {}).get("status", "unknown"),
                                                               "questions": len(diagnostic._candidates(db, vid, n))} for n in chain],
            "in_progress": str(open_.id) if open_ else None, "last": _out(db, last)["result"] if last else None}


@router.post("/attempts")
def start(body: StartIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, enr = load_offering(db, p, body.offering_id)
    if enr is None:
        raise ApiError(403, "learners_only", "Only enrolled learners take diagnostics")
    _, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    a = db.scalar(select(Attempt).where(Attempt.user_id == p.id, Attempt.version_id == vid, Attempt.kind == body.kind,
                                        Attempt.target_node == body.node_id, Attempt.status == "in_progress"))
    if a:  # an interrupted session resumes where it stopped
        return _out(db, a)
    if body.kind == "practice" and not body.override:
        gaps = [s.node_id for s in db.scalars(select(KnowledgeState).where(
            KnowledgeState.user_id == p.id, KnowledgeState.version_id == vid, KnowledgeState.status == "support",
            KnowledgeState.node_id.in_(diagnostic.graph.prerequisites(diagnostic.edges(db, vid), body.node_id))))]
        if gaps:
            names = diagnostic.names_for(db, vid)
            raise ApiError(409, "prerequisite_gap", f"Your evidence shows a gap in {', '.join(names.get(g, g) for g in gaps)}, which this builds on. "
                           "Fix it first, or choose to practise anyway.", details={"prerequisites": gaps})
    now = datetime.now(UTC)
    a = Attempt(tenant_id=p.tenant_id, user_id=p.id, offering_id=off.id, version_id=vid, kind=body.kind, target_node=body.node_id,
                status="in_progress", started_at=now, updated_at=now, state={})
    db.add(a)
    db.flush()
    if body.kind == "practice":
        a.state = _next_practice(db, {"node": body.node_id, "asked": [], "current": None, "tries": 0, "return_to": body.return_to or {"node": body.node_id}},
                                 p.id, vid, str(a.id))
    else:
        st = diagnostic.start(db, p.id, db.get(Course, off.course_id), vid, body.node_id, body.return_to)
        a.state = diagnostic.advance(db, st, p.id, vid, str(a.id))
    db.commit()
    return _out(db, a)


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    return _out(db, _mine(db, p, attempt_id))


@router.post("/attempts/{attempt_id}/responses")
def respond(attempt_id: uuid.UUID, body: AnswerIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _mine(db, p, attempt_id)
    if a.status != "in_progress":
        raise ApiError(409, "attempt_closed", "This check is already finished")
    st = a.state
    cur = st.get("current")
    if not cur or cur["item_id"] != str(body.item_id):
        raise ApiError(409, "not_current_item", "Answer the question that is on screen")
    if len(str(body.answer)) > 4000:
        raise ApiError(422, "answer_too_long", "Answer is too long")
    it = db.get(Item, body.item_id)
    sc = scoring.score(it, body.answer, cur.get("params"))
    db.add(Response(tenant_id=a.tenant_id, attempt_id=a.id, user_id=p.id, version_id=a.version_id, item_id=it.id, item_revision=it.revision,
                    node_id=cur["node"], answer=body.answer, params=cur.get("params"), correct=sc["correct"], tag=sc["tag"],
                    hinted=a.kind == "practice" and st.get("tries", 0) > 0, btl=it.btl, is_transfer=it.is_transfer, context=it.context,
                    created_at=datetime.now(UTC)))
    if a.kind == "practice":
        return _practice_feedback(db, a, it, sc, p)
    diagnostic.record(db, st, sc["correct"], a.version_id)
    a.state = diagnostic.advance(db, st, p.id, a.version_id, str(a.id))
    a.updated_at = datetime.now(UTC)
    flag_modified(a, "state")
    db.commit()
    return _out(db, a) | {"saved": True}  # no right/wrong during a diagnostic; results come at the end


@router.post("/attempts/{attempt_id}/finish")
def finish(attempt_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _mine(db, p, attempt_id)
    if a.status == "finished":
        return _out(db, a)
    st = a.state
    st["current"] = None
    responses = list(db.scalars(select(Response).where(Response.attempt_id == a.id)))
    if a.kind == "practice":  # mastery is decided by POST /attempts/{id}/evaluate
        result = {"answered": len(responses), "correct": sum(bool(r.correct) for r in responses), "return_to": st.get("return_to")}
    else:
        result = diagnostic.outcome(db, st, a.version_id, diagnostic.names_for(db, a.version_id))
        result["decisions"] = [str(d.id) for d in rules.apply_diagnostic(db, a, responses, result)]
    st["result"] = result
    a.state, a.status = st, "finished"
    a.finished_at = a.updated_at = datetime.now(UTC)
    flag_modified(a, "state")
    db.commit()
    return _out(db, a)


# ---------------------------------------------------------------- practice (single concept; sets and tests arrive in step 20)
def _next_practice(db: Session, st: dict, user_id, vid, seed: str) -> dict:
    seen = {str(i) for i in db.scalars(select(Response.item_id).where(Response.user_id == user_id, Response.version_id == vid))}
    items = [i for i in db.scalars(select(Item).where(Item.version_id == vid, Item.status == "approved", Item.knowledge_ids.contains([st["node"]]),
                                                      Item.type.in_((*scoring.auto_types(), "short")), Item.mode.in_(("practice", "both"))))
             if str(i.id) not in st["asked"]]
    items.sort(key=lambda i: (str(i.id) in seen, i.difficulty, i.external_id))
    st["tries"] = 0
    st["current"] = ({"item_id": str(items[0].id), "node": st["node"], "purpose": "practice", "params": scoring.pick_params(items[0], seed)}
                     if items else None)
    return st


def _hint(db: Session, it: Item, tag: str | None, tries: int) -> str:
    """Authored hint first, then the misconception the answer matches, then the lesson's hints. Never the answer."""
    from app.models import Asset
    if it.hints:
        return it.hints[min(tries - 1, len(it.hints) - 1)]
    assets = list(db.scalars(select(Asset).where(Asset.version_id == it.version_id, Asset.node_id == it.knowledge_ids[0], Asset.status == "approved",
                                                 Asset.kind.in_(("misconception", "lesson")), Asset.language == "en")))
    misc = next((a.content.get("text") for a in assets if a.kind == "misconception" and a.content.get("id") == tag), None)
    if misc:
        return f"Check you are not doing this: {misc[0].lower()}{misc[1:]}."
    lesson = next((a.content for a in assets if a.kind == "lesson" and a.level == "standard"), {})
    hints = lesson.get("hints") or ["Re-read the question and work through a small example by hand."]
    return hints[min(tries - 1, len(hints) - 1)]


def _practice_feedback(db: Session, a: Attempt, it: Item, sc: dict, p: Principal) -> dict:
    from app.routes.help import suggestion
    st = a.state
    fb: dict = {"correct": sc["correct"]}
    if sc["correct"] is None:
        fb["message"] = "Saved. Your teacher will mark this one."
    if sc["correct"]:
        fb["solution"] = (it.scoring or {}).get("solution")  # practice only: shown after a correct answer
    if sc["correct"] is False:
        st["tries"] = st.get("tries", 0) + 1
        fb["hint"] = _hint(db, it, sc["tag"], st["tries"])
        db.flush()
        out = rules.evaluate(db, a.tenant_id, p.id, a.version_id, st["node"], now=datetime.now(UTC), return_node=a.target_node)
        if out["action"] in ("alternative", "probe", "faculty_support", "remediate"):
            inp, _ = rules.gather(db, p.id, a.version_id, st["node"], now=datetime.now(UTC))
            out["avoid"] = [inp["last_method"], *inp["unhelpful_methods"]]
            fb["suggest"] = suggestion(db, a.version_id, st["node"], out, inp["recent_tags"])
        if st["tries"] >= 3:
            fb["moved_on"] = True
    if sc["correct"] is not False or st["tries"] >= 3:
        st["asked"].append(st["current"]["item_id"])
        _next_practice(db, st, p.id, a.version_id, str(a.id))
    a.state, a.updated_at = dict(st), datetime.now(UTC)
    flag_modified(a, "state")
    db.commit()
    return _out(db, a) | {"saved": True, "feedback": fb}

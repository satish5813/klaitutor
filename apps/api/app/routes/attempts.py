"""Step 16: diagnostics on the shared attempts API (practice and exams join in step 20)."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app import diagnostic, gaps, ladder, learner, proctor, readiness, rules, scoring
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Attempt, Course, Item, KnowledgeState, Offering, Response, Rubric, User
from app.routes.study import _node, learner_version
from app.security import Principal, audit, current_principal, load_offering

router = APIRouter(tags=["diagnostics"])
PURPOSE = {"confirm": "Confirming something you learned before", "screen": "Checking where to start", "trace": "Checking a building block",
           "practice": "Practice", "ladder": "Topic exam"}


class StartIn(BaseModel):
    offering_id: uuid.UUID
    kind: str = Field("diagnostic", pattern="^(diagnostic|practice|ladder)$")
    mode: str = Field("topic", pattern="^(topic|prereq)$")  # ladder only: the topic exam or the prerequisite check
    node_id: str = Field(max_length=80)
    return_to: dict | None = None
    override: bool = False  # practise despite a prerequisite gap (the learner's choice)
    notice_accepted: bool = False  # proctored topic exam: the learner has read what is captured and why
    devices: str = Field("none", pattern="^(granted|denied|none)$")  # result of the explicit device and screen check
    retake_reason: str | None = Field(None, max_length=20)  # when this repeats an earlier attempt: one of learner.REASONS


class ProctorEventIn(BaseModel):
    kind: str = Field(pattern="^(" + "|".join(proctor.CLIENT_KINDS) + ")$")


class AnswerIn(BaseModel):
    item_id: uuid.UUID
    answer: dict


def _mine(db: Session, p: Principal, attempt_id: uuid.UUID) -> Attempt:
    a = db.get(Attempt, attempt_id)
    if a is None or a.user_id != p.id or a.tenant_id != p.tenant_id:
        raise not_found("attempt")
    return a


def _max(a: Attempt) -> int | None:
    st = a.state
    if a.kind == "diagnostic":
        return diagnostic.MAX_ITEMS
    if a.kind == "ladder":
        return len(st.get("order") or [i for ids in st.get("plan", {}).values() for i in ids])
    return None


def _out(db: Session, a: Attempt) -> dict:
    st = a.state
    cur = st.get("current")
    q = None
    if cur and a.status == "in_progress":
        it = db.get(Item, uuid.UUID(cur["item_id"]))
        q = scoring.present(it, cur.get("params")) | {"node": cur["node"], "purpose": cur.get("label") or PURPOSE[cur["purpose"]],
                                                      "stage": gaps.stage(it.difficulty), "btl": it.btl}
    names = diagnostic.names_for(db, a.version_id)
    return {"id": str(a.id), "kind": a.kind, "status": a.status, "offering_id": str(a.offering_id), "target": a.target_node,
            "target_name": names.get(a.target_node), "return_to": st.get("return_to"),
            "progress": {"answered": len(st.get("asked", [])), "max": _max(a)}, "question": q, "mode": st.get("mode"),
            "proctoring": {k: v for k, v in st["proctor"].items() if k != "ref"} if st.get("proctor") else None,
            "result": ladder.evaluate(db, a) if a.kind == "ladder" and a.status == "finished" else st.get("result"),
            "started_at": a.started_at.isoformat()}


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


@router.get("/ladder")
def ladder_overview(offering_id: uuid.UUID, node: str, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The topic's levels, where the learner stands, and the next step (exam, notes, prerequisite check, retake)."""
    _, vid = learner_version(db, p, offering_id)
    _node(db, vid, node)
    names = diagnostic.names_for(db, vid)
    lv = ladder.levels(db, vid, node)
    nxt = ladder.next_step(db, p.id, vid, node)
    passed = ladder.passed_levels(db, ladder.history(db, p.id, vid, node))
    return {"node": node, "name": names.get(node, node), "policy": ladder.POLICY, "names": {k: names.get(k, k) for k in _mentioned(nxt)},
            "levels": [{"btl": b, "name": ladder.LEVEL.get(b, ""), "questions": len(its), "written": sum(ladder.written(i) for i in its),
                        "passed": b in passed} for b, its in lv.items()],
            "proctoring": proctor.topic_config(db.get(Course, db.get(Offering, offering_id).course_id)), "proctor_service": proctor.status(), **nxt}


def _mentioned(nxt: dict) -> set[str]:
    out = set(nxt.get("targets") or [])
    for r in (nxt.get("last") or {}).get("study") or []:
        out.add(r["node"])
    for r in (nxt.get("prereq") or {}).get("prerequisites") or []:
        out.add(r["node"])
    return out


@router.post("/attempts")
def start(body: StartIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, enr = load_offering(db, p, body.offering_id)
    if enr is None:
        raise ApiError(403, "learners_only", "Only enrolled learners take diagnostics")
    _, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    readiness.guard(db, p.id, off, vid, [body.node_id])
    pc, alternative = None, False
    if body.kind == "ladder" and body.mode == "topic":  # only the topic exam can be proctored, never the prerequisite check
        pc = proctor.topic_config(db.get(Course, off.course_id))
        if pc["mode"] == "off":
            pc = None
        elif not body.notice_accepted:
            raise ApiError(409, "device_check_required", "Read the exam notice first", details={"proctoring": pc})
        else:
            alternative = pc["mode"] == "av" and body.devices != "granted"
            if alternative and pc["alternative"] == "contact":
                proctor.record(db, None, p.id, None, "access_requested", tenant_id=p.tenant_id, devices=body.devices, offering_id=str(off.id),
                               topic=diagnostic.names_for(db, vid).get(body.node_id, body.node_id))
                db.commit()
                raise ApiError(409, "alternative_arranged", "Your teacher has been told you need another way to take this exam. They will contact you; "
                               "nothing is counted against you.")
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
    if body.kind == "ladder":
        nxt = ladder.next_step(db, p.id, vid, body.node_id)
        if body.mode == "prereq":
            if nxt["step"] != "prereq_check":
                raise ApiError(409, "no_prerequisite_check", "There is no prerequisite check to take for this topic now")
            st = ladder.start_prereq(db, p.id, vid, body.node_id, nxt["targets"], body.return_to)
        else:
            hist = ladder.history(db, p.id, vid, body.node_id)
            st = ladder.start_topic(db, p.id, vid, body.node_id, ladder.passed_levels(db, hist), body.return_to)
            if not st["levels"] and not st["done"]:
                raise ApiError(409, "no_questions", "This topic has no approved questions yet")
        a.state = ladder.advance(db, st, vid)
        if pc:
            a.state["proctor"] = proctor.begin(db, a, pc, alternative)
    elif body.kind == "practice":
        a.state = _next_practice(db, {"node": body.node_id, "asked": [], "current": None, "tries": 0, "return_to": body.return_to or {"node": body.node_id}},
                                 p.id, vid, str(a.id))
    else:
        st = diagnostic.start(db, p.id, db.get(Course, off.course_id), vid, body.node_id, body.return_to)
        a.state = diagnostic.advance(db, st, p.id, vid, str(a.id))
    if info := learner.retake_info(db, p.id, a, body.retake_reason):
        a.state = {**a.state, "retake": info}
    db.commit()
    return _out(db, a)


@router.get("/me/learning-record")
def learning_record(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The learner's own record by module and topic, with retakes and reasons. Private: staff see class totals only."""
    _, vid = learner_version(db, p, offering_id)
    return learner.snapshot(db, p.id, vid)


class ReasonIn(BaseModel):
    reason: str = Field(max_length=20)


@router.put("/attempts/{attempt_id}/retake-reason")
def retake_reason(attempt_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _mine(db, p, attempt_id)
    if body.reason not in learner.REASONS or not a.state.get("retake"):
        raise ApiError(422, "not_a_retake", "Choose one of the listed reasons, for an attempt that repeats an earlier one")
    a.state = {**a.state, "retake": {**a.state["retake"], "reason": body.reason}}
    db.commit()
    return {"ok": True}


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
    if a.kind == "ladder":
        ladder.record(st, str(it.id), sc["correct"])
        a.state = ladder.advance(db, st, a.version_id)
    else:
        diagnostic.record(db, st, sc["correct"], a.version_id)
        a.state = diagnostic.advance(db, st, p.id, a.version_id, str(a.id))
    a.updated_at = datetime.now(UTC)
    flag_modified(a, "state")
    db.commit()
    return _out(db, a) | {"saved": True}  # no right/wrong during a diagnostic or topic exam; results come at the end


@router.post("/attempts/{attempt_id}/finish")
def finish(attempt_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _mine(db, p, attempt_id)
    if a.status == "finished":
        return _out(db, a)
    st = a.state
    st["current"] = None
    responses = list(db.scalars(select(Response).where(Response.attempt_id == a.id)))
    if a.kind == "ladder":
        if st.get("proctor"):
            proctor.end(db, a, "submit")
            st["proctor"]["capturing"] = False
        result = ladder.evaluate(db, a)
    elif a.kind == "practice":  # mastery is decided by POST /attempts/{id}/evaluate
        first: dict = {}
        for r in sorted(responses, key=lambda r: r.created_at):
            first.setdefault(r.item_id, r.correct)  # questions, not tries: a hinted retry does not count twice
        result = {"answered": len(first), "correct": sum(c is True for c in first.values()), "return_to": st.get("return_to")}
        result["report"] = practice_report(db, a.version_id, responses, st.get("node"), st.get("stopped_at"))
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
def practice_report(db: Session, vid, responses: list[Response], node: str | None = None, stopped_at: str | None = None) -> dict:
    """Staged report from the first answer to each question (gaps-v1). A study suggestion, not a mastery decision. A question that names
    no prerequisites of its own points to the topic's direct prerequisites."""
    first: dict = {}
    for r in sorted(responses, key=lambda r: r.created_at):
        first.setdefault(r.item_id, r.correct)
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_(list(first))))} if first else {}
    pre = sorted(diagnostic.graph.prerequisites(diagnostic.edges(db, vid), node)) if node else []
    rows = [{"difficulty": items[k].difficulty, "correct": c, "needs": (items[k].scoring or {}).get("needs") or pre} for k, c in first.items() if k in items]
    return gaps.report(rows, diagnostic.names_for(db, vid), stopped_at)


PER_STAGE = 4  # ponytail: fixed questions per stage; make it a course setting if faculty ask


def _next_practice(db: Session, st: dict, user_id, vid, seed: str) -> dict:
    """Pyramid order: easy, then medium, then hard, at most PER_STAGE each. A stage whose marked first answers are under two thirds right
    stops the practice there, so the report shows where it broke down."""
    seen = {str(i) for i in db.scalars(select(Response.item_id).where(Response.user_id == user_id, Response.version_id == vid))}
    pool = list(db.scalars(select(Item).where(Item.version_id == vid, Item.status == "approved", Item.knowledge_ids.contains([st["node"]]),
                                              Item.type.in_((*scoring.auto_types(), "short", "case")), Item.mode.in_(("practice", "both")))))
    shown = gaps.example_ids(db, vid, st["node"])
    pool = [i for i in pool if i.id not in shown]
    stage_of = {str(i.id): gaps.stage(i.difficulty) for i in pool}
    first: dict[str, bool | None] = {}
    for r in db.scalars(select(Response).where(Response.attempt_id == uuid.UUID(seed)).order_by(Response.created_at)):
        first.setdefault(str(r.item_id), r.correct)
    st["tries"], st["current"] = 0, None
    for s in gaps.STAGES:
        done = [x for x in st["asked"] if stage_of.get(x) == s]
        left = sorted((i for i in pool if stage_of[str(i.id)] == s and str(i.id) not in st["asked"]), key=lambda i: (str(i.id) in seen, i.external_id))
        if left and len(done) < PER_STAGE:
            st["stage"] = s
            st["current"] = {"item_id": str(left[0].id), "node": st["node"], "purpose": "practice", "params": scoring.pick_params(left[0], seed)}
            return st
        marked = [first[x] for x in done if first.get(x) is not None]
        if marked and sum(marked) * 3 < len(marked) * 2:
            st["stopped_at"] = s
            return st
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


@router.post("/attempts/{attempt_id}/proctor/events")
def proctor_event(attempt_id: uuid.UUID, body: ProctorEventIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Browser events during a proctored topic exam (full screen, screen share, camera, tab). Recorded for a person to review; never scored."""
    a = _mine(db, p, attempt_id)
    pr = (a.state or {}).get("proctor")
    if a.status != "in_progress" or not pr:
        raise ApiError(409, "not_capturing", "This exam is not proctored or already finished")
    proctor.record(db, a, a.user_id, None, body.kind)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- teacher marks for written answers in a topic exam (ladder-v1)
class CriterionScore(BaseModel):
    id: str = Field(max_length=40)
    score: float = Field(ge=0)


class MarkIn(BaseModel):
    criteria: list[CriterionScore]
    note: str = Field("", max_length=2000)


def _criteria(db: Session, it: Item) -> list[dict]:
    rub = db.scalar(select(Rubric).where(Rubric.version_id == it.version_id, Rubric.external_id == it.rubric_id)) if it.rubric_id else None
    return rub.criteria if rub else [{"id": "c1", "text": "Matches the model solution, with the working shown", "max": float(it.marks or 1)}]


def _staff_offering(db: Session, p: Principal, offering_id) -> Offering:
    off = db.get(Offering, offering_id)
    if off is None or off.tenant_id != p.tenant_id or not p.staff_for_offering(off, "faculty", "coordinator", "admin"):
        raise not_found("offering")
    return off


@router.get("/faculty/offerings/{offering_id}/written-answers")
def written_answers(offering_id: uuid.UUID, marked: bool = False, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Written answers from topic exams: waiting for a mark (default) or already marked."""
    off = _staff_offering(db, p, offering_id)
    q = (select(Response, Item, User).join(Attempt, Attempt.id == Response.attempt_id).join(Item, Item.id == Response.item_id)
         .join(User, User.id == Response.user_id).where(Attempt.offering_id == off.id, Attempt.kind == "ladder"))
    q = q.where(Response.marking.is_not(None)) if marked else q.where(Response.correct.is_(None))
    names: dict = {}
    out = []
    for r, it, u in db.execute(q.order_by(Response.created_at)).all():
        if r.version_id not in names:
            names[r.version_id] = diagnostic.names_for(db, r.version_id)
        out.append({"id": str(r.id), "learner": u.display_name, "topic": names[r.version_id].get(r.node_id, r.node_id), "level": it.btl,
                    "level_name": ladder.LEVEL.get(it.btl, ""), "question": (it.stem or {}).get("text", ""), "answer": str((r.answer or {}).get("value", "")),
                    "solution": (it.scoring or {}).get("solution", ""), "criteria": _criteria(db, it), "marking": r.marking,
                    "created_at": r.created_at.isoformat()})
    return out


@router.put("/faculty/responses/{response_id}/mark")
def mark(response_id: uuid.UUID, body: MarkIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    r = db.get(Response, response_id)
    a = db.get(Attempt, r.attempt_id) if r else None
    if r is None or a is None or a.kind != "ladder" or r.tenant_id != p.tenant_id:
        raise not_found("answer")
    _staff_offering(db, p, a.offering_id)
    it = db.get(Item, r.item_id)
    crit = {c["id"]: c for c in _criteria(db, it)}
    if {c.id for c in body.criteria} != set(crit):
        raise ApiError(422, "criteria_mismatch", "Score every rubric criterion once")
    for c in body.criteria:
        if c.score > float(crit[c.id]["max"]):
            raise ApiError(422, "score_too_high", f"{crit[c.id]['text']}: at most {crit[c.id]['max']}")
    total, out_of = round(sum(c.score for c in body.criteria), 2), round(sum(float(c["max"]) for c in crit.values()), 2)
    r.correct = total >= ladder.PASS_SHARE * out_of
    r.marking = {"criteria": [c.model_dump() for c in body.criteria], "total": total, "out_of": out_of, "note": body.note, "by": str(p.id),
                 "at": datetime.now(UTC).isoformat(), "rule": f"passes at {int(ladder.PASS_SHARE * 100)}% of the rubric"}
    audit(db, request, p, "ladder.mark", "response", r.id, total=total, out_of=out_of, passed=r.correct)
    db.commit()
    return {"id": str(r.id), "correct": r.correct, "marking": r.marking}

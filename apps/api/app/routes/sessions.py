"""Step 20: practice sets, micro-checks, topic/module/major tests and controlled exams on blueprints.

Forms are assembled once on the server and kept in the attempt (refresh keeps the same questions and values). Answers
are saved as you go; scoring happens once, at submit, under a row lock. Practice sets are unlimited and formative;
controlled tests enforce attempt limits and server time, and results wait for faculty release."""
import hashlib
import random
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app import diagnostic, game, gaps, proctor, readiness, retake, runner, scoring
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Attempt, Blueprint, Enrollment, Item, Offering, Response, User
from app.routes.attempts import _hint
from app.routes.plan import evaluate_attempt
from app.routes.study import learner_version
from app.security import Principal, audit, current_principal, load_offering

router = APIRouter(tags=["sessions"])
GRACE = timedelta(seconds=60)  # network slack after the deadline; saves after it are refused
TEST_TYPES = ("mcq", "multi", "numeric", "coding", "short", "case")


class StartIn(BaseModel):
    offering_id: uuid.UUID
    blueprint_id: uuid.UUID
    notice_accepted: bool = False  # proctored tests: the learner has read what is captured and why
    devices: str = Field("none", pattern="^(granted|denied|none)$")  # result of the explicit device check


class ProctorEventIn(BaseModel):
    kind: str = Field(pattern="^(" + "|".join(proctor.CLIENT_KINDS) + ")$")


class SaveIn(BaseModel):
    item_id: uuid.UUID
    answer: dict
    explanation: str | None = Field(None, max_length=2000)
    time_ms: int = Field(0, ge=0, le=3_600_000)
    flagged: bool | None = None


class EventIn(BaseModel):
    type: str = Field(pattern="^(focus|blur|heartbeat|hint)$")
    item_id: uuid.UUID | None = None
    active_ms: int = Field(0, ge=0, le=600_000)


class UnlockIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class AccommodationIn(BaseModel):
    extra_time_pct: int = Field(0, ge=0, le=100)
    note: str = Field("", max_length=300)


def _now() -> datetime:
    return datetime.now(UTC)


def accommodations(db: Session, user_id) -> dict:
    u = db.get(User, user_id)
    return (u.preferences or {}).get("accommodations") or {"extra_time_pct": 0}


def _kind(bp: Blueprint) -> str:
    return "exam" if bp.controlled else "set"


def _band(db: Session, user_id, bp: Blueprint) -> int:
    """Difficulty stepping across formative retries: up after ≥ 80 %, down after < 50 %."""
    last = db.scalar(select(Attempt).where(Attempt.user_id == user_id, Attempt.blueprint_id == bp.id, Attempt.status == "finished")
                     .order_by(Attempt.finished_at.desc()))
    band = (last.state.get("band") if last else None) or 2
    pct = ((last.state.get("result") or {}).get("percent") if last else None)
    if pct is not None:
        band += 1 if pct >= 80 else -1 if pct < 50 else 0
    return max(1, min(5, band))


def assemble(db: Session, bp: Blueprint, user_id, vid, seed: str, band: int) -> list[dict]:
    """Blueprint cells → a form. Items not yet given to this learner first (no replacement until the pool runs out),
    then the least recently given. A per-attempt seed gives each learner a parallel form and fresh parameter values."""
    history: dict[str, int] = {}
    for i, a in enumerate(db.scalars(select(Attempt).where(Attempt.user_id == user_id, Attempt.blueprint_id == bp.id).order_by(Attempt.started_at))):
        for f in a.state.get("form", []):
            history[f["item_id"]] = i + 1
    seen = set(db.scalars(select(Response.item_id).where(Response.user_id == user_id, Response.version_id == vid))) if bp.controlled else set()
    rng = random.Random(int(hashlib.sha256(seed.encode()).hexdigest(), 16))
    modes = ("controlled", "both") if bp.controlled else ("practice", "both")
    form, taken = [], set()
    types = [t for t in TEST_TYPES if t != "coding" or runner.available()]  # coding needs the isolated runner
    for cell in bp.cells:
        q = select(Item).where(Item.version_id == vid, Item.status == "approved", Item.knowledge_ids.contains([cell["knowledge_id"]]),
                               Item.mode.in_(modes), Item.type.in_([cell["type"]] if cell.get("type") else types))
        if cell.get("btl"):
            q = q.where(Item.btl == cell["btl"])
        shown = gaps.example_ids(db, vid, cell["knowledge_id"])
        pool = [i for i in db.scalars(q) if str(i.id) not in taken and i.id not in shown]
        rng.shuffle(pool)
        # a controlled test prefers questions this learner has not met in practice
        pool.sort(key=lambda i: (history.get(str(i.id), 0), i.id in seen, 0 if bp.controlled else abs(i.difficulty - band)))
        count = int(cell.get("count", 1))
        chosen = pool[:count]
        per = (cell["marks"] / count) if cell.get("marks") is not None else None
        for it in chosen:
            taken.add(str(it.id))
            form.append({"item_id": str(it.id), "node": cell["knowledge_id"], "params": scoring.pick_params(it, seed),
                         "marks": round(per, 4) if per is not None else it.marks, "difficulty": it.difficulty})
    if not bp.controlled:
        form.sort(key=lambda f: f["difficulty"])  # easier first within a practice set
    return form


def _deadline(a: Attempt) -> datetime | None:
    d = a.state.get("deadline")
    return datetime.fromisoformat(d) if d else None


def _mine(db: Session, p: Principal, sid, lock: bool = False) -> Attempt:
    a = db.get(Attempt, sid, with_for_update=lock, populate_existing=lock)
    if a is None or a.user_id != p.id or a.tenant_id != p.tenant_id or a.kind not in ("set", "exam"):
        raise not_found("session")
    return a


def _view(db: Session, a: Attempt) -> dict:
    st, bp = a.state, db.get(Blueprint, a.blueprint_id)
    dl = _deadline(a)
    out = {"id": str(a.id), "kind": a.kind, "status": a.status,
           "blueprint": {"id": str(bp.id), "title": bp.title, "kind": bp.kind, "controlled": bp.controlled},
           "offering_id": str(a.offering_id), "server_time": _now().isoformat(), "deadline": dl.isoformat() if dl else None,
           "remaining_s": max(0, int((dl - _now()).total_seconds())) if dl else None, "accommodations": st.get("accommodations"),
           "started_at": a.started_at.isoformat(), "flagged": st.get("flagged", [])}
    if pr := st.get("proctor"):
        out["proctoring"] = {k: pr.get(k) for k in ("mode", "camera", "microphone", "alternative", "protected", "status", "reason")}
        if a.status == "in_progress" and pr.get("capturing"):
            out["proctoring"]["client"] = pr.get("client")
    if a.status == "in_progress":
        items = {str(i.id): i for i in db.scalars(select(Item).where(Item.id.in_([uuid.UUID(f["item_id"]) for f in st["form"]])))}
        out["questions"] = [scoring.present(items[f["item_id"]], f["params"]) | {"node": f["node"], "marks": f["marks"] if a.kind == "exam" else None,
                                                                                  "saved": st["answers"].get(f["item_id"], {}).get("answer"),
                                                                                  "explanation": st["answers"].get(f["item_id"], {}).get("explanation")}
                            for f in st["form"]]
    else:
        released = a.kind == "set" or st.get("released")
        out["result"] = st.get("result") if released else {"submitted": True, "released": False,
                                                              "message": "Submitted. Your teacher releases results after everyone has finished."}
        out["submitted_at"] = a.finished_at.isoformat() if a.finished_at else None
        out["auto_submitted"] = st.get("auto_submitted", False)
    return out


def _expire(db: Session, a: Attempt) -> bool:
    """Server time decides: past deadline + grace the saved answers are submitted."""
    dl = _deadline(a)
    if a.status == "in_progress" and dl and _now() > dl + GRACE:
        _submit(db, a, auto=True)
        return True
    return False


@router.get("/offerings/{offering_id}/assessments")
def assessments(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    out, names = [], diagnostic.names_for(db, vid)
    for bp in db.scalars(select(Blueprint).where(Blueprint.version_id == vid, Blueprint.kind.notin_(("diagnostic", "readiness")))
                         .order_by(Blueprint.controlled, Blueprint.title)):
        mine = list(db.scalars(select(Attempt).where(Attempt.user_id == p.id, Attempt.blueprint_id == bp.id).order_by(Attempt.started_at.desc())))
        done = [a for a in mine if a.status == "finished"]
        last = done[0] if done else None
        released = bool(last and (last.kind == "set" or last.state.get("released")))
        out.append({"id": str(bp.id), "ref": bp.external_id, "title": bp.title, "kind": bp.kind, "controlled": bp.controlled,
                    "questions": sum(int(c.get("count", 1)) for c in bp.cells),
                    "nodes": list(dict.fromkeys(c["knowledge_id"] for c in bp.cells)), "duration_min": bp.duration_min if bp.controlled else None,
                    "max_attempts": bp.max_attempts, "used": len(mine), "in_progress": next((str(a.id) for a in mine if a.status == "in_progress"), None),
                    "last": (last.state.get("result") or {}).get("percent") if released else None, "last_id": str(last.id) if last else None,
                    "awaiting_release": bool(last) and not released, "proctoring": proctor.config(bp),
                    "retake": retake.state(db, p.id, bp, mine, names)})
    return {"offering_id": str(off.id), "accommodations": accommodations(db, p.id), "items": out, "proctor_service": proctor.status()}


@router.post("/sessions")
def start(body: StartIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, enr = load_offering(db, p, body.offering_id)
    if enr is None:
        raise ApiError(403, "learners_only", "Only enrolled learners take tests")
    _, vid = learner_version(db, p, body.offering_id)
    bp = db.get(Blueprint, body.blueprint_id)
    if bp is None or bp.version_id != vid or bp.kind == "diagnostic":
        raise not_found("test")
    open_ = db.scalar(select(Attempt).where(Attempt.user_id == p.id, Attempt.blueprint_id == bp.id, Attempt.status == "in_progress"))
    if open_ and not _expire(db, open_):
        return _view(db, open_)  # refresh or a second device resumes the same form
    if bp.kind != "readiness":
        readiness.guard(db, p.id, off, vid, [c["knowledge_id"] for c in bp.cells])
    used = len(list(db.scalars(select(Attempt.id).where(Attempt.user_id == p.id, Attempt.blueprint_id == bp.id))))
    if bp.controlled and bp.max_attempts is not None and used >= bp.max_attempts:
        raise ApiError(409, "attempts_exhausted", f"You have used all {bp.max_attempts} attempt(s) for this test")
    if bp.controlled:
        mine = list(db.scalars(select(Attempt).where(Attempt.user_id == p.id, Attempt.blueprint_id == bp.id).order_by(Attempt.started_at.desc())))
        rt = retake.state(db, p.id, bp, mine, diagnostic.names_for(db, vid))
        if b := retake.blocks(rt):
            raise ApiError(409, b[0], b[1], details={"retake": rt})
    if bp.controlled:
        other = db.scalar(select(Attempt).where(Attempt.user_id == p.id, Attempt.kind == "exam", Attempt.status == "in_progress"))
        if other and not _expire(db, other):
            raise ApiError(409, "exam_open", "Finish the test you already started first")
    pc = proctor.config(bp)
    if pc["mode"] != "off" and not body.notice_accepted:
        raise ApiError(409, "device_check_required", "Read the proctoring notice first", details={"proctoring": pc})
    alternative = pc["mode"] == "av" and body.devices != "granted"
    if alternative and pc["alternative"] == "contact":
        proctor.record(db, None, p.id, bp.id, "access_requested", tenant_id=p.tenant_id, devices=body.devices)
        db.commit()
        raise ApiError(409, "alternative_arranged", "Your teacher has been told you need another way to take this test. They will contact you; "
                       "nothing is counted against you.")
    now = _now()
    a = Attempt(tenant_id=p.tenant_id, user_id=p.id, offering_id=off.id, version_id=vid, kind=_kind(bp), blueprint_id=bp.id,
                target_node=bp.cells[0]["knowledge_id"] if bp.cells else None, status="in_progress", started_at=now, updated_at=now, state={})
    db.add(a)
    db.flush()
    band = 2 if bp.controlled else _band(db, p.id, bp)
    form = assemble(db, bp, p.id, vid, f"{p.id}:{a.id}", band)
    if not form:
        db.rollback()
        raise ApiError(409, "no_items", "This test has no approved questions yet")
    acc = accommodations(db, p.id)
    minutes = bp.duration_min * (1 + acc.get("extra_time_pct", 0) / 100) if bp.controlled else None
    a.state = {"form": form, "answers": {}, "flagged": [], "band": band, "accommodations": acc,
               "deadline": (now + timedelta(minutes=minutes)).isoformat() if minutes else None,
               "track": {"active_ms": 0, "breaks": 0, "blurred_at": None}}
    if pc["mode"] != "off":
        a.state["proctor"] = proctor.begin(db, a, pc, alternative)
    db.commit()
    return _view(db, a)


@router.get("/offerings/{offering_id}/readiness")
def my_readiness(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The prerequisite check before the course: per subject, the topics found weak and whether each is now shown."""
    off, vid = learner_version(db, p, offering_id)
    st = readiness.state(db, p.id, off, vid)
    db.commit()  # the checks are created on first sight, in step with the prerequisite topics
    return st


@router.get("/sessions/{session_id}")
def get_session(session_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _mine(db, p, session_id)
    if _expire(db, a):
        db.commit()
    return _view(db, a)


@router.put("/sessions/{session_id}/answers")
def save(session_id: uuid.UUID, body: SaveIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _mine(db, p, session_id, lock=True)
    if _expire(db, a):
        db.commit()
        raise ApiError(409, "time_up", "Time is up. Your saved answers were submitted.")
    if a.status != "in_progress":
        raise ApiError(409, "session_closed", "This test is already submitted")
    iid = str(body.item_id)
    if iid not in {f["item_id"] for f in a.state["form"]}:
        raise ApiError(422, "not_in_form", "That question is not part of this test")
    if len(str(body.answer)) > 4000:
        raise ApiError(422, "answer_too_long", "Answer is too long")
    st = a.state
    rec = st["answers"].setdefault(iid, {"edits": 0, "changes": [], "time_ms": 0, "hints": 0})
    if rec.get("answer") is not None and rec.get("answer") != body.answer:
        rec["edits"] += 1
    if rec.get("answer") != body.answer:
        rec["changes"] = [*rec["changes"], {"answer": body.answer, "at": _now().isoformat()}][-20:]  # choice history, capped
    rec["answer"] = body.answer
    if body.explanation is not None:
        rec["explanation"] = body.explanation
    rec["time_ms"] += body.time_ms
    if body.flagged is not None:
        st["flagged"] = sorted((set(st["flagged"]) | {iid}) if body.flagged else (set(st["flagged"]) - {iid}))
    a.updated_at = _now()
    flag_modified(a, "state")
    db.commit()
    dl = _deadline(a)
    return {"saved": True, "saved_at": a.updated_at.isoformat(), "remaining_s": max(0, int((dl - _now()).total_seconds())) if dl else None}


@router.post("/sessions/{session_id}/events")
def event(session_id: uuid.UUID, body: EventIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Study-behaviour evidence for the learner and faculty: active time, breaks and hints. Never a penalty."""
    a = _mine(db, p, session_id, lock=True)
    if a.status != "in_progress":
        raise ApiError(409, "session_closed", "This test is already submitted")
    st, tr = a.state, a.state["track"]
    out: dict = {"ok": True}
    if body.type == "hint":
        if a.kind == "exam":
            raise ApiError(403, "no_hints_in_tests", "Hints are not available in a controlled test")
        iid = str(body.item_id)
        f = next((f for f in st["form"] if f["item_id"] == iid), None)
        if f is None:
            raise ApiError(422, "not_in_form", "That question is not part of this test")
        rec = st["answers"].setdefault(iid, {"edits": 0, "changes": [], "time_ms": 0, "hints": 0})
        rec["hints"] += 1
        out["hint"] = _hint(db, db.get(Item, body.item_id), None, rec["hints"])
    elif body.type == "blur":
        tr["breaks"] += 1
        tr["blurred_at"] = _now().isoformat()
        if st.get("proctor"):
            proctor.record(db, a, a.user_id, a.blueprint_id, "tab_hidden")
    elif body.type == "focus":
        tr["blurred_at"] = None
        if st.get("proctor"):
            proctor.record(db, a, a.user_id, a.blueprint_id, "tab_visible")
    tr["active_ms"] += body.active_ms
    flag_modified(a, "state")
    db.commit()
    return out


@router.post("/sessions/{session_id}/proctor/events")
def proctor_event(session_id: uuid.UUID, body: ProctorEventIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Device events from the browser during capture. Recorded for a person to review; never scored or penalised."""
    a = _mine(db, p, session_id, lock=True)
    pr = a.state.get("proctor") or {}
    if a.status != "in_progress" or pr.get("mode") != "av" or pr.get("status") not in ("active", "unavailable"):
        raise ApiError(409, "not_capturing", "Nothing is being captured for this session")
    proctor.record(db, a, a.user_id, a.blueprint_id, body.kind)
    db.commit()
    return {"ok": True}


def _submit(db: Session, a: Attempt, auto: bool = False) -> None:
    """Score once. The caller holds the row lock (or is the expiry path inside a locked request)."""
    st = a.state
    if st.get("proctor"):
        proctor.end(db, a, "auto_submit" if auto else "submit")
        st["proctor"]["capturing"] = False
    items = {str(i.id): i for i in db.scalars(select(Item).where(Item.id.in_([uuid.UUID(f["item_id"]) for f in st["form"]])))}
    prior = {(str(r.item_id), str(r.params)) for r in db.scalars(select(Response).where(Response.user_id == a.user_id, Response.version_id == a.version_id))}
    now, detail, got, total, pending = _now(), [], 0.0, 0.0, 0.0
    for f in st["form"]:
        it, rec = items[f["item_id"]], st["answers"].get(f["item_id"], {})
        total += f["marks"]
        ans = rec.get("answer")
        if ans is None:
            detail.append({"item_id": f["item_id"], "node": f["node"], "answered": False, "correct": False, "marks": 0, "out_of": f["marks"]})
            continue
        if it.type == "case":  # open response: teacher marks it
            sc = {"correct": None, "tag": None}
        else:
            sc = scoring.score(it, ans, f["params"])
        repeat = (f["item_id"], str(f["params"])) in prior
        db.add(Response(tenant_id=a.tenant_id, attempt_id=a.id, user_id=a.user_id, version_id=a.version_id, item_id=it.id, item_revision=it.revision,
                        node_id=f["node"], answer=ans | ({"explanation": rec["explanation"]} if rec.get("explanation") else {}), params=f["params"],
                        correct=sc["correct"], tag=sc["tag"], hinted=rec.get("hints", 0) > 0, repeat=repeat, btl=it.btl, is_transfer=it.is_transfer,
                        context=it.context, created_at=now))
        m = f["marks"] if sc["correct"] else 0
        got += m
        pending += f["marks"] if sc["correct"] is None else 0
        detail.append({"item_id": f["item_id"], "node": f["node"], "answered": True, "correct": sc["correct"], "marks": m, "out_of": f["marks"],
                       "repeat": repeat, "hints": rec.get("hints", 0), "edits": rec.get("edits", 0), "time_ms": rec.get("time_ms", 0),
                       "solution": (it.scoring or {}).get("solution") if a.kind == "set" else None, "your_answer": ans})
    pct = round(100 * got / total, 2) if total else 0
    st["result"] = {"marks": round(got, 2), "total": round(total, 2), "pending_marks": round(pending, 2), "percent": pct, "items": detail,
                    "repeats": sum(bool(d.get("repeat")) for d in detail), "track": st["track"]}
    if a.kind == "set":  # practice only: points never leak how a timed test went
        st["result"]["xp"] = sum(game.answer_xp(d.get("correct"), bool(d.get("hints")), bool(d.get("repeat"))) for d in detail if d.get("answered"))
    st["auto_submitted"] = auto
    a.state, a.status, a.finished_at, a.updated_at = dict(st), "finished", now, now
    flag_modified(a, "state")
    db.flush()
    if a.kind == "set":  # formative: evidence goes to the rule engine at once
        st["result"]["evaluation"] = evaluate_attempt(db, a)
        a.state = dict(st)
        flag_modified(a, "state")


@router.post("/sessions/{session_id}/submit")
def submit(session_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    a = _mine(db, p, session_id, lock=True)  # concurrent submits queue here; the second sees "finished"
    if a.status == "in_progress":
        _submit(db, a)
        db.commit()
    return _view(db, a)


# ---------------------------------------------------------------- staff: release and accommodations
def _staff(db: Session, p: Principal, offering_id, *roles) -> Offering:
    off = db.get(Offering, offering_id)
    if off is None or off.tenant_id != p.tenant_id or not p.staff_for_offering(off, *roles):
        raise not_found("offering")
    return off


@router.get("/faculty/offerings/{offering_id}/tests")
def staff_tests(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off = _staff(db, p, offering_id, "faculty", "coordinator", "admin", "auditor")
    vids = {off.current_version_id, *db.scalars(select(Attempt.version_id).where(Attempt.offering_id == off.id).distinct())} - {None}
    out = []
    for bp in db.scalars(select(Blueprint).where(Blueprint.version_id.in_(vids), Blueprint.controlled.is_(True))):
        atts = list(db.scalars(select(Attempt).where(Attempt.offering_id == off.id, Attempt.blueprint_id == bp.id)))
        out.append({"id": str(bp.id), "ref": bp.external_id, "title": bp.title, "kind": bp.kind, "in_progress": sum(a.status == "in_progress" for a in atts),
                    "submitted": sum(a.status == "finished" for a in atts), "released": sum(bool(a.state.get("released")) for a in atts)})
    return out


@router.post("/faculty/offerings/{offering_id}/tests/{blueprint_id}/release")
def release(offering_id: uuid.UUID, blueprint_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off = _staff(db, p, offering_id, "faculty", "coordinator", "admin")
    n = 0
    for a in db.scalars(select(Attempt).where(Attempt.offering_id == off.id, Attempt.blueprint_id == blueprint_id, Attempt.status == "finished")
                        .with_for_update()):
        if a.state.get("released"):
            continue
        a.state = {**a.state, "released": True, "released_at": _now().isoformat()}
        flag_modified(a, "state")
        db.flush()
        a.state = {**a.state, "result": {**a.state["result"], "evaluation": evaluate_attempt(db, a)}}
        flag_modified(a, "state")
        n += 1
    audit(db, request, p, "test.release", "blueprint", blueprint_id, offering=str(off.id), attempts=n)
    db.commit()
    return {"released": n}


@router.get("/faculty/offerings/{offering_id}/tests/{blueprint_id}/results")
def staff_results(offering_id: uuid.UUID, blueprint_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """One row per learner who took the test: last result, release, and where they are on prepare-then-retake."""
    off = _staff(db, p, offering_id, "faculty", "coordinator", "admin", "auditor")
    bp = db.get(Blueprint, blueprint_id)
    if bp is None or bp.tenant_id != p.tenant_id or not bp.controlled:
        raise not_found("test")
    names = diagnostic.names_for(db, bp.version_id)
    by: dict = {}
    for a in db.scalars(select(Attempt).where(Attempt.offering_id == off.id, Attempt.blueprint_id == bp.id).order_by(Attempt.started_at.desc())):
        by.setdefault(a.user_id, []).append(a)
    rows = []
    for uid, atts in by.items():
        u, last = db.get(User, uid), next((a for a in atts if a.status == "finished"), None)
        rows.append({"user_id": str(uid), "name": u.display_name, "attempts": len(atts), "in_progress": any(a.status == "in_progress" for a in atts),
                     "percent": (last.state.get("result") or {}).get("percent") if last else None, "released": bool(last and last.state.get("released")),
                     "retake": retake.state(db, uid, bp, atts, names)})
    rows.sort(key=lambda r: r["name"])
    return {"id": str(bp.id), "title": bp.title, "max_attempts": bp.max_attempts, "rule": (bp.settings or {}).get("retake"), "learners": rows}


@router.post("/faculty/offerings/{offering_id}/tests/{blueprint_id}/learners/{user_id}/unlock")
def unlock_retake(offering_id: uuid.UUID, blueprint_id: uuid.UUID, user_id: uuid.UUID, body: UnlockIn, request: Request,
                  db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """A teacher opens the retake without the preparation (for example after illness). Attempt limits still apply."""
    off = _staff(db, p, offering_id, "faculty", "coordinator", "admin")
    bp = db.get(Blueprint, blueprint_id)
    if bp is None or bp.tenant_id != p.tenant_id:
        raise not_found("test")
    atts = list(db.scalars(select(Attempt).where(Attempt.offering_id == off.id, Attempt.blueprint_id == bp.id, Attempt.user_id == user_id)
                           .order_by(Attempt.started_at.desc())))
    rt = retake.state(db, user_id, bp, atts, {})
    if not rt or rt["state"] != "prepare":
        raise ApiError(409, "nothing_to_unlock", "This learner is not waiting to prepare for a retake")
    last = db.get(Attempt, retake.unlock_id(rt), with_for_update=True)
    last.state = {**last.state, "retake_unlocked": {"by": str(p.id), "at": _now().isoformat(), "reason": body.reason}}
    flag_modified(last, "state")
    audit(db, request, p, "test.retake_unlock", "attempt", last.id, offering=str(off.id), reason=body.reason)
    db.commit()
    return retake.state(db, user_id, bp, atts, diagnostic.names_for(db, bp.version_id))


@router.get("/faculty/offerings/{offering_id}/readiness")
def staff_readiness(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Every enrolled learner's prerequisite readiness."""
    off = _staff(db, p, offering_id, "faculty", "coordinator", "admin", "auditor")
    rows = []
    for enr in db.scalars(select(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.status == "active")):
        vid = enr.version_id or off.current_version_id
        st = readiness.state(db, enr.user_id, off, vid)
        if st["state"] == "not_needed":
            continue
        rows.append({"user_id": str(enr.user_id), "name": db.get(User, enr.user_id).display_name, **st})
    db.commit()
    rows.sort(key=lambda r: r["name"])
    return {"policy": readiness.POLICY, "learners": rows}


@router.post("/faculty/offerings/{offering_id}/readiness/learners/{user_id}/waive")
def waive_readiness(offering_id: uuid.UUID, user_id: uuid.UUID, body: UnlockIn, request: Request, db: Session = Depends(get_db),
                    p: Principal = Depends(current_principal)):
    """A teacher lets one learner into the course without finishing the prerequisites (for example, shown elsewhere)."""
    off = _staff(db, p, offering_id, "faculty", "coordinator", "admin")
    enr = db.scalar(select(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.user_id == user_id))
    if enr is None:
        raise not_found("learner")
    vid = enr.version_id or off.current_version_id
    if readiness.state(db, user_id, off, vid)["state"] not in ("not_taken", "prepare"):
        raise ApiError(409, "nothing_to_waive", "This learner is not waiting on prerequisites")
    readiness.waive(db, db.get(User, user_id), off, p.id, body.reason)
    audit(db, request, p, "readiness.waive", "user", user_id, offering=str(off.id), reason=body.reason)
    db.commit()
    return readiness.state(db, user_id, off, vid)


@router.put("/faculty/offerings/{offering_id}/learners/{user_id}/accommodations")
def set_accommodations(offering_id: uuid.UUID, user_id: uuid.UUID, body: AccommodationIn, request: Request, db: Session = Depends(get_db),
                       p: Principal = Depends(current_principal)):
    off = _staff(db, p, offering_id, "coordinator", "admin")
    enr = db.scalar(select(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.user_id == user_id))
    if enr is None:
        raise not_found("learner")
    u = db.get(User, user_id)
    u.preferences = {**(u.preferences or {}), "accommodations": {"extra_time_pct": body.extra_time_pct, "note": body.note, "approved_by": str(p.id)}}
    audit(db, request, p, "accommodation.set", "user", user_id, extra_time_pct=body.extra_time_pct)
    db.commit()
    return u.preferences["accommodations"]

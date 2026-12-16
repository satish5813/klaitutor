"""Step 22: voice interviews (viva). Explicit mic start in the browser, typed fallback at any time, transcript review,
deterministic next-question policy, and faculty approval before an assessed viva counts."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app import diagnostic, readiness, transcribe, viva
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Assignment, Attempt, Item, KnowledgeNode, Offering, Response, Submission, User, VivaSession, VivaTurn
from app.routes.help import controlled_in_progress
from app.routes.study import _node, learner_version
from app.security import Principal, audit, current_principal, load_offering

router = APIRouter(tags=["viva"])


class StartIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str | None = Field(None, max_length=80)
    assignment_id: uuid.UUID | None = None
    language: str = Field("en", pattern="^(en|te)$")
    mic: str = Field("unknown", pattern="^(granted|denied|unknown)$")


class TurnIn(BaseModel):
    action: str = Field("answer", pattern="^(answer|repeat|skip)$")
    text: str | None = Field(None, max_length=3000)
    source: str = Field("typed", pattern="^(typed|browser|server)$")
    confidence: float | None = Field(None, ge=0, le=1)
    audio_seconds: int = Field(0, ge=0, le=600)


class ConfirmIn(BaseModel):
    text: str = Field(min_length=1, max_length=3000)


class ApproveIn(BaseModel):
    turns: list[dict] = []  # [{id, correct}] overrides of the automatic word check
    note: str = Field("", max_length=2000)


def _now() -> datetime:
    return datetime.now(UTC)


def _topics_under(db: Session, vid, root: str) -> list[str]:
    """Concepts below a module (or week) in course order; a concept is its own list."""
    rows = list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == vid).order_by(KnowledgeNode.position)))
    kids: dict[str | None, list[KnowledgeNode]] = {}
    for n in rows:
        kids.setdefault(n.parent_external_id, []).append(n)
    out, stack = [], [root]
    while stack:
        cur = stack.pop(0)
        for n in kids.get(cur, []):
            (out.append(n.external_id) if n.kind == "concept" else stack.append(n.external_id))
    return out or [root]


def _bank(db: Session, vid, nodes: list[str]) -> dict:
    bank: dict[str, dict[str, str]] = {}
    for it in db.scalars(select(Item).where(Item.version_id == vid, Item.status == "approved", Item.type == "oral").order_by(Item.external_id)):
        for n in it.knowledge_ids:
            if n in nodes:
                bank.setdefault(n, {}).setdefault((it.scoring or {}).get("level", "definition"), str(it.id))
    return bank


def _ask(db: Session, s: VivaSession, kind: str) -> VivaTurn | None:
    st = s.state
    if kind == "end" or not st.get("node"):
        return None
    it = db.get(Item, uuid.UUID(st["bank"][st["node"]][st["level"]]))
    if kind == "follow_up":
        prompt = (it.scoring or {}).get("follow_up") or "Can you say a little more?"
    else:
        prompt = (it.stem.get("translations") or {}).get(s.language) or it.stem["text"]
    n = len(list(db.scalars(select(VivaTurn.id).where(VivaTurn.session_id == s.id)))) + 1
    t = VivaTurn(tenant_id=s.tenant_id, session_id=s.id, n=n, item_id=it.id, node_id=st["node"], level=st["level"], prompt_kind=kind, prompt=prompt,
                 created_at=_now())
    db.add(t)
    db.flush()
    return t


def _turns(db: Session, s: VivaSession) -> list[VivaTurn]:
    return list(db.scalars(select(VivaTurn).where(VivaTurn.session_id == s.id).order_by(VivaTurn.n)))


def _view(db: Session, s: VivaSession, staff: bool = False) -> dict:
    turns = _turns(db, s)
    names = diagnostic.names_for(db, s.version_id)
    cur = next((t for t in turns if t.status in ("asked", "needs_confirmation")), None) if s.status == "in_progress" else None
    show = staff or s.kind == "practice" or s.status == "approved"

    def tv(t: VivaTurn) -> dict:
        d = {"id": str(t.id), "n": t.n, "node": t.node_id, "level": t.level, "prompt_kind": t.prompt_kind, "prompt": t.prompt, "answer": t.answer,
             "status": t.status, "source": t.source, "corrected": t.corrected, "repeats": t.repeats}
        if show:
            final = t.faculty_correct if t.faculty_correct is not None else t.correct
            d |= {"correct": final}
            if s.kind == "practice" and t.status == "scored" and not t.correct:
                d["key_ideas"] = (db.get(Item, t.item_id).scoring or {}).get("solution")
        if staff:
            d |= {"auto_correct": t.correct, "faculty_correct": t.faculty_correct, "confidence": t.confidence, "audio_seconds": t.audio_seconds}
        return d
    out = {"id": str(s.id), "kind": s.kind, "status": s.status, "language": s.language, "mode": s.mode, "offering_id": str(s.offering_id),
           "assignment_id": str(s.assignment_id) if s.assignment_id else None, "nodes": [{"id": n, "name": names.get(n, n)} for n in s.state.get("queue", [])],
           "title": s.state.get("title"),
           "current": None, "turns": [tv(t) for t in turns if t.status == "scored"], "audio_seconds": s.audio_seconds,
           "transcription": {"server": transcribe.status(), "browser": True},
           "result": s.result if show else ({"message": "Your teacher reviews the viva before it counts."} if s.status == "completed" else None)}
    if cur:
        out["current"] = {"turn_id": str(cur.id), "n": cur.n, "prompt": cur.prompt, "prompt_kind": cur.prompt_kind, "level": cur.level, "node": cur.node_id,
                          "node_name": names.get(cur.node_id, cur.node_id), "repeats": cur.repeats,
                          "needs_confirmation": cur.status == "needs_confirmation", "transcript": cur.answer if cur.status == "needs_confirmation" else None,
                          "confidence": cur.confidence if cur.status == "needs_confirmation" else None}
    if staff:
        u = db.get(User, s.user_id)
        out["learner"] = u.display_name
    return out


def _mine(db: Session, p: Principal, sid, lock: bool = False) -> VivaSession:
    s = db.get(VivaSession, sid, with_for_update=lock, populate_existing=lock)
    if s is None or s.user_id != p.id or s.tenant_id != p.tenant_id:
        raise not_found("viva")
    return s


def _finish(db: Session, s: VivaSession) -> None:
    s.status = "completed"
    s.result = {"policy": viva.POLICY, "summary": viva.summary(s.state.get("outcome", {})), "turns": s.state.get("turns", 0)}
    for t in _turns(db, s):
        if t.status in ("asked", "needs_confirmation"):
            t.status = "skipped"


@router.get("/offerings/{offering_id}/viva")
def available(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    names = diagnostic.names_for(db, vid)
    nodes = sorted({n for it in db.scalars(select(Item).where(Item.version_id == vid, Item.status == "approved", Item.type == "oral"))
                    for n in it.knowledge_ids})
    assessed = []
    for a in db.scalars(select(Assignment).where(Assignment.version_id == vid)):
        if not a.settings.get("viva"):
            continue
        sub = db.scalar(select(Submission).where(Submission.assignment_id == a.id, Submission.user_id == p.id, Submission.status != "draft"))
        s = db.scalar(select(VivaSession).where(VivaSession.assignment_id == a.id, VivaSession.user_id == p.id))
        assessed.append({"assignment_id": str(a.id), "title": a.title, "ready": sub is not None, "session": str(s.id) if s else None,
                         "status": s.status if s else None})
    mine = db.scalars(select(VivaSession).where(VivaSession.user_id == p.id, VivaSession.offering_id == off.id)
                      .order_by(VivaSession.created_at.desc()).limit(20))
    modules = []
    for m in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.kind == "module").order_by(KnowledgeNode.position)):
        ready = [n for n in _topics_under(db, vid, m.external_id) if n in nodes]
        if len(ready) >= 2:
            modules.append({"node": m.external_id, "name": m.name, "topics": len(ready)})
    return {"practice": [{"node": n, "name": names.get(n, n)} for n in nodes], "modules": modules, "assessed": assessed, "transcription": transcribe.status(),
            "sessions": [{"id": str(s.id), "kind": s.kind, "status": s.status, "nodes": s.state.get("queue", []), "title": s.state.get("title"),
                          "created_at": s.created_at.isoformat()} for s in mine]}


@router.post("/viva/sessions")
def start(body: StartIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, enr = load_offering(db, p, body.offering_id)
    if enr is None:
        raise ApiError(403, "learners_only", "Only enrolled learners take a viva")
    _, vid = learner_version(db, p, body.offering_id)
    if controlled_in_progress(db, p.id, off.id):
        raise ApiError(423, "help_paused", "Finish your open test first")
    readiness.guard(db, p.id, off, vid, [body.node_id] if body.node_id else None)
    if body.assignment_id:
        a = db.get(Assignment, body.assignment_id)
        if a is None or a.version_id != vid or not a.settings.get("viva"):
            raise not_found("viva")
        if db.scalar(select(Submission.id).where(Submission.assignment_id == a.id, Submission.user_id == p.id, Submission.status != "draft")) is None:
            raise ApiError(409, "submit_first", "Submit the work first; the viva is about it")
        prior = db.scalar(select(VivaSession).where(VivaSession.assignment_id == a.id, VivaSession.user_id == p.id))
        if prior and prior.status == "in_progress":
            return _view(db, prior)
        if prior:
            raise ApiError(409, "viva_done", "You have already completed this viva")
        nodes, kind = list(a.node_ids), "assessed"
    elif body.node_id:
        root = _node(db, vid, body.node_id)
        nodes, kind = _topics_under(db, vid, body.node_id), "practice"
        prior = db.scalar(select(VivaSession).where(VivaSession.user_id == p.id, VivaSession.kind == "practice", VivaSession.status == "in_progress",
                                                    VivaSession.offering_id == off.id))
        if prior and prior.state.get("nodes", prior.state.get("queue")) == nodes:
            return _view(db, prior)
    else:
        raise ApiError(422, "target_required", "Choose a concept or an assignment")
    st = viva.first(viva.start(nodes, _bank(db, vid, nodes), max_turns=max(viva.MAX_TURNS, 2 * len(nodes) + 2)))
    st["nodes"] = nodes
    if body.node_id and root.kind != "concept":
        st["title"] = f"Module viva: {root.name}"
    if not st["node"]:
        raise ApiError(409, "no_questions", "There are no approved viva questions for this yet")
    s = VivaSession(tenant_id=p.tenant_id, user_id=p.id, offering_id=off.id, version_id=vid, assignment_id=body.assignment_id, kind=kind,
                    language=body.language, mode="typed" if body.mic == "denied" else "voice", state=st, created_at=_now(), updated_at=_now())
    db.add(s)
    db.flush()
    _ask(db, s, "question")
    db.commit()
    return _view(db, s)


@router.get("/viva/{session_id}")
def get_viva(session_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    return _view(db, _mine(db, p, session_id))


def _current(db: Session, s: VivaSession, turn_id=None) -> VivaTurn:
    if s.status != "in_progress":
        raise ApiError(409, "viva_closed", "This viva is finished")
    t = db.scalar(select(VivaTurn).where(VivaTurn.session_id == s.id, VivaTurn.status.in_(("asked", "needs_confirmation"))))
    if t is None or (turn_id and t.id != turn_id):
        raise ApiError(409, "not_current_turn", "Answer the question on screen")
    return t


def _score_and_advance(db: Session, s: VivaSession, t: VivaTurn) -> None:
    it = db.get(Item, t.item_id)
    t.correct = viva.score(t.answer or "", (it.scoring or {}).get("accept_any", []))
    t.status = "scored"
    st, kind = viva.advance(dict(s.state), t.correct)
    s.state = st
    flag_modified(s, "state")
    if _ask(db, s, kind) is None:
        _finish(db, s)
    s.updated_at = _now()


@router.post("/viva/{session_id}/turns")
def turn(session_id: uuid.UUID, body: TurnIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _mine(db, p, session_id, lock=True)
    t = _current(db, s)
    if body.action == "repeat":  # hearing it again is never counted against the learner
        t.repeats += 1
        db.commit()
        return _view(db, s)
    if t.status == "needs_confirmation":
        raise ApiError(409, "confirm_transcript", "Check the transcript of your last answer first")
    if body.action == "skip":
        t.answer, t.source = "", "typed"
    else:
        if not (body.text or "").strip():
            raise ApiError(422, "empty_answer", "Say or type an answer, or choose to skip")
        t.answer, t.source, t.confidence = body.text.strip(), body.source, body.confidence
        if body.source != "typed":
            t.audio_seconds = body.audio_seconds
            s.audio_seconds += body.audio_seconds
        else:
            s.mode = "typed" if s.mode == "typed" or not s.audio_seconds else s.mode
    if body.action == "answer" and body.source != "typed" and (body.confidence is None or body.confidence < viva.CONFIRM_BELOW):
        t.status = "needs_confirmation"  # unclear recording: the learner checks the words before anything is scored
        db.commit()
        return _view(db, s)
    _score_and_advance(db, s, t)
    db.commit()
    return _view(db, s)


@router.post("/viva/{session_id}/turns/{turn_id}/confirm")
def confirm(session_id: uuid.UUID, turn_id: uuid.UUID, body: ConfirmIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _mine(db, p, session_id, lock=True)
    t = _current(db, s, turn_id)
    if t.status != "needs_confirmation":
        raise ApiError(409, "nothing_to_confirm", "This answer does not need checking")
    t.corrected = body.text.strip() != (t.answer or "")
    t.answer = body.text.strip()
    _score_and_advance(db, s, t)
    db.commit()
    return _view(db, s)


@router.post("/viva/{session_id}/audio")
async def audio(session_id: uuid.UUID, file: UploadFile = File(...), seconds: int = Form(...), db: Session = Depends(get_db),
                p: Principal = Depends(current_principal)):
    """Server transcription (opt-in). Returns words for the learner to review; nothing is scored here."""
    s = _mine(db, p, session_id)
    _current(db, s)
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise ApiError(413, "payload_too_large", "Recordings are limited to 10 MB")
    try:
        r = transcribe.transcribe(db, s.tenant_id, data, seconds, s.language, s.user_id)
    except transcribe.Unavailable as e:
        raise ApiError(503, "transcription_unavailable", f"{e} Type your answer instead.")
    db.commit()
    return r


@router.post("/viva/{session_id}/finish")
def finish(session_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _mine(db, p, session_id, lock=True)
    if s.status == "in_progress":
        _finish(db, s)
        s.updated_at = _now()
        db.commit()
    return _view(db, s)


# ---------------------------------------------------------------- faculty
def _staff(db: Session, p: Principal, s: VivaSession | None, *roles) -> VivaSession:
    if s is None or s.tenant_id != p.tenant_id or s.kind != "assessed" or s.status == "in_progress" \
            or not p.staff_for_offering(db.get(Offering, s.offering_id), *(roles or ("faculty", "coordinator", "admin", "auditor"))):
        raise not_found("viva")
    return s


@router.get("/faculty/viva")
def faculty_list(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off = db.get(Offering, offering_id)
    if off is None or off.tenant_id != p.tenant_id or not p.staff_for_offering(off, "faculty", "coordinator", "admin", "auditor"):
        raise not_found("offering")
    out = []
    for s in db.scalars(select(VivaSession).where(VivaSession.offering_id == off.id, VivaSession.kind == "assessed", VivaSession.status != "in_progress")
                        .order_by(VivaSession.updated_at)):
        out.append({"id": str(s.id), "learner": db.get(User, s.user_id).display_name, "assignment": db.get(Assignment, s.assignment_id).title,
                    "status": s.status, "turns": s.state.get("turns", 0), "audio_seconds": s.audio_seconds, "at": s.updated_at.isoformat()})
    return out


@router.get("/faculty/viva/{session_id}")
def faculty_view(session_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _staff(db, p, db.get(VivaSession, session_id))
    audit(db, request, p, "evidence.access", "viva_session", s.id)
    db.commit()
    return _view(db, s, staff=True)


@router.post("/faculty/viva/{session_id}/approve")
def approve(session_id: uuid.UUID, body: ApproveIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Faculty confirm or correct each answer; only then does the viva count (marks and learning evidence)."""
    s = _staff(db, p, db.get(VivaSession, session_id, with_for_update=True), "faculty", "coordinator", "admin")
    if s.status == "approved":
        raise ApiError(409, "already_approved", "This viva is already approved")
    turns = {str(t.id): t for t in _turns(db, s) if t.status == "scored"}
    changed = 0
    for o in body.turns:
        t = turns.get(str(o.get("id")))
        if t is None or not isinstance(o.get("correct"), bool):
            raise ApiError(422, "unknown_turn", "Corrections must name answered turns with true or false")
        if o["correct"] != t.correct:
            t.faculty_correct, changed = o["correct"], changed + 1
    levels: dict[tuple, dict] = {}
    for t in sorted(turns.values(), key=lambda t: t.n):
        ok = t.faculty_correct if t.faculty_correct is not None else t.correct
        k = (t.node_id, t.level)
        lv = levels.setdefault(k, {"item": t.item_id, "passed": False, "via_follow_up": False, "turns": []})
        lv["turns"].append(t)
        if ok and not lv["passed"]:
            lv["passed"], lv["via_follow_up"] = True, t.prompt_kind == "follow_up"
    marks = total = 0.0
    ev = Attempt(tenant_id=s.tenant_id, user_id=s.user_id, offering_id=s.offering_id, version_id=s.version_id, kind="viva", status="finished",
                 state={"viva_session": str(s.id)}, started_at=s.created_at, updated_at=_now(), finished_at=_now())
    db.add(ev)
    db.flush()
    for (node, _level), lv in levels.items():
        it = db.get(Item, lv["item"])
        total += it.marks
        marks += it.marks if lv["passed"] else 0
        last = lv["turns"][-1]
        db.add(Response(tenant_id=s.tenant_id, attempt_id=ev.id, user_id=s.user_id, version_id=s.version_id, item_id=it.id, item_revision=it.revision,
                        node_id=node, answer={"value": last.answer, "viva": str(s.id)}, params=None, correct=lv["passed"], tag=None,
                        hinted=lv["via_follow_up"], btl=it.btl, is_transfer=it.is_transfer, context=it.context, created_at=_now()))
    summary = {n: {"highest": None, "levels": {}} for n, _ in levels}
    for (node, level), lv in levels.items():
        summary[node]["levels"][level] = lv["passed"]
        if lv["passed"]:
            summary[node]["highest"] = level
    s.result = {**(s.result or {}), "summary": summary, "marks": marks, "total": total, "note": body.note, "corrections": changed}
    s.status, s.approved_by, s.approved_at, s.updated_at = "approved", p.id, _now(), _now()
    audit(db, request, p, "viva.approve", "viva_session", s.id, marks=marks, corrections=changed)
    db.commit()
    return _view(db, s, staff=True)

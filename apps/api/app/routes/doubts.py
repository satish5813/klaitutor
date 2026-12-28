"""Step 19: Ask Teacher. Cheapest source first; generated answers stay private until a teacher approves them."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app import aiconfig, doubts
from app.config import settings
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import CourseVersion, Doubt, Faq, Offering, User
from app.routes.help import controlled_in_progress
from app.routes.study import _node, learner_version
from app.security import Principal, audit, current_principal, load_offering, require

router = APIRouter(tags=["doubts"])
LANG = "^(en|te)$"


class AskIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str | None = Field(None, max_length=80)
    question: str = Field(min_length=3, max_length=1000)
    language: str = Field("en", pattern=LANG)
    context: dict | None = None


class FollowIn(BaseModel):
    text: str = Field(min_length=2, max_length=1000)


class FeedbackIn(BaseModel):
    helpful: bool


class FacultyAnswerIn(BaseModel):
    text: str = Field(min_length=2, max_length=4000)
    publish_question: str | None = Field(None, max_length=1000)  # de-identified wording for the shared FAQ


class ApproveIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    answer: str = Field(min_length=2, max_length=4000)


def _learner(db: Session, p: Principal, offering_id):
    off, enr = load_offering(db, p, offering_id)
    if enr is None:
        raise ApiError(403, "learners_only", "Only enrolled learners ask doubts here")
    if controlled_in_progress(db, p.id, off.id):
        raise ApiError(423, "help_paused", "Ask Teacher is paused while a controlled test is open")
    return off, learner_version(db, p, offering_id)[1]


def _staff_offering(db: Session, p: Principal, offering_id) -> Offering:
    off = db.get(Offering, offering_id)
    if off is None or off.tenant_id != p.tenant_id or not p.staff_for_offering(off, "faculty", "coordinator", "admin"):
        raise not_found("offering")
    return off


def _view(d: Doubt, staff: bool = False, db: Session | None = None) -> dict:
    out = {"id": str(d.id), "offering_id": str(d.offering_id), "node_id": d.node_id, "language": d.language, "status": d.status,
           "messages": d.messages, "helpful": d.helpful, "created_at": d.created_at.isoformat()}
    if staff and db is not None:
        u = db.get(User, d.user_id)
        out["learner"] = u.display_name if u else None
        out["model_calls"] = d.model_calls
    return out


def _reply(db: Session, p: Principal, d: Doubt, course_id, q: str) -> None:
    r = doubts.answer(db, tenant_id=p.tenant_id, user_id=p.id, vid=d.version_id, course_id=course_id, node=d.node_id, language=d.language, q=q)
    now = datetime.now(UTC).isoformat()
    d.messages = [*d.messages, {"role": "learner", "text": q, "at": now},
                  {"role": "tutor", "text": r["text"], "source": r["source"], "citations": r["citations"], "faq_id": r["faq_id"], "note": r["note"], "at": now}]
    d.model_calls += r["model_calls"]
    d.status = "answered" if r["supported"] else "awaiting_faculty"
    d.helpful, d.updated_at = None, datetime.now(UTC)
    flag_modified(d, "messages")


@router.get("/faqs")
def suggested(offering_id: uuid.UUID, node_id: str | None = None, q: str = "", language: str = "en", db: Session = Depends(get_db),
              p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    if controlled_in_progress(db, p.id, off.id):
        return {"paused": True, "items": []}
    rows = [f for f in doubts.faqs(db, vid, node_id, language) if f.status == "approved"]
    rows.sort(key=lambda f: (-doubts.jaccard(q, f.question) if q else 0, f.node_id != node_id, -f.helpful))
    return {"paused": False, "items": [{"id": str(f.id), "question": f.question, "answer": f.answer, "citations": f.citations, "node_id": f.node_id,
                                        "language": f.language} for f in rows[:5]]}


@router.post("/doubts")
def ask(body: AskIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = _learner(db, p, body.offering_id)
    if body.node_id:
        _node(db, vid, body.node_id)
    now = datetime.now(UTC)
    d = Doubt(tenant_id=p.tenant_id, user_id=p.id, offering_id=off.id, version_id=vid, node_id=body.node_id, language=body.language,
              messages=[], model_calls=0, created_at=now, updated_at=now)
    db.add(d)
    _reply(db, p, d, off.course_id, body.question.strip())
    db.commit()
    return _view(d)


@router.get("/doubts")
def my_doubts(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    learner_version(db, p, offering_id)
    rows = db.scalars(select(Doubt).where(Doubt.user_id == p.id, Doubt.offering_id == offering_id).order_by(Doubt.updated_at.desc()).limit(50))
    return [_view(d) for d in rows]


def _get(db: Session, p: Principal, doubt_id) -> tuple[Doubt, bool]:
    d = db.get(Doubt, doubt_id)
    if d is None or d.tenant_id != p.tenant_id:
        raise not_found("doubt")
    if d.user_id == p.id:
        return d, False
    off = db.get(Offering, d.offering_id)
    if p.staff_for_offering(off, "faculty", "coordinator", "admin"):
        return d, True
    raise not_found("doubt")


@router.get("/doubts/{doubt_id}")
def get_doubt(doubt_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    d, staff = _get(db, p, doubt_id)
    return _view(d, staff, db)


@router.post("/doubts/{doubt_id}/messages")
def follow_up(doubt_id: uuid.UUID, body: FollowIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    d, staff = _get(db, p, doubt_id)
    if staff:
        raise ApiError(403, "use_faculty_answer", "Teachers answer through the faculty desk")
    off, _ = _learner(db, p, d.offering_id)
    _reply(db, p, d, off.course_id, body.text.strip())
    db.commit()
    return _view(d)


@router.post("/doubts/{doubt_id}/feedback")
def feedback(doubt_id: uuid.UUID, body: FeedbackIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    d, staff = _get(db, p, doubt_id)
    if staff:
        raise not_found("doubt")
    d.helpful = body.helpful
    last = next((m for m in reversed(d.messages) if m["role"] in ("tutor", "faculty")), None)
    if last and last.get("faq_id"):
        f = db.get(Faq, uuid.UUID(last["faq_id"]))
        if f:
            f.helpful, f.not_helpful = f.helpful + int(body.helpful), f.not_helpful + int(not body.helpful)
    db.commit()
    return _view(d) | {"can_escalate": not body.helpful and d.status != "awaiting_faculty"}


@router.post("/doubts/{doubt_id}/escalate")
def escalate(doubt_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    d, staff = _get(db, p, doubt_id)
    if staff:
        raise not_found("doubt")
    d.status, d.updated_at = "awaiting_faculty", datetime.now(UTC)
    db.commit()
    return _view(d)


# ---------------------------------------------------------------- faculty desk
@router.get("/faculty/offerings")
def faculty_offerings(db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    newest = select(Offering).where(Offering.tenant_id == p.tenant_id).order_by(Offering.created_at.desc())
    offs = [o for o in db.scalars(newest) if p.staff_for_offering(o, "faculty", "coordinator", "admin")]
    waiting = dict(db.execute(select(Doubt.offering_id, func.count()).where(Doubt.status == "awaiting_faculty", Doubt.offering_id.in_([o.id for o in offs]))
                              .group_by(Doubt.offering_id)).all()) if offs else {}
    return [{"id": str(o.id), "title": o.title, "waiting": waiting.get(o.id, 0)} for o in offs]


@router.get("/faculty/doubts")
def faculty_doubts(offering_id: uuid.UUID, status: str | None = None, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    _staff_offering(db, p, offering_id)
    q = select(Doubt).where(Doubt.offering_id == offering_id)
    if status:
        q = q.where(Doubt.status == status)
    drafts = db.scalars(select(Faq).join(CourseVersion, CourseVersion.id == Faq.version_id).join(Offering, Offering.course_id == CourseVersion.course_id)
                        .where(Offering.id == offering_id, Faq.status == "draft", Faq.origin == "generated"))
    return {"doubts": [_view(d, True, db) for d in db.scalars(q.order_by(Doubt.updated_at.desc()).limit(100))],
            "drafts": [{"id": str(f.id), "question": f.question, "answer": f.answer, "citations": f.citations, "supported": f.supported,
                        "node_id": f.node_id, "language": f.language} for f in drafts]}


@router.get("/faculty/offerings/{offering_id}/assistant")
def assistant_learning(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """How the Ask Teacher assistant learns: answers kept, questions waiting, repeats, and the training set."""
    off = _staff_offering(db, p, offering_id)
    out = doubts.learning(db, off.id, off.current_version_id)
    out["model"] = {"local": settings.local_llm_model, "paid": "off" if aiconfig.get(db, p.tenant_id).mode == "off" else "on"}
    return out


@router.get("/faculty/offerings/{offering_id}/assistant/training-set")
def assistant_training_set(offering_id: uuid.UUID, request: Request, split: str | None = None, db: Session = Depends(get_db),
                           p: Principal = Depends(current_principal)):
    if split not in (None, "train", "valid"):
        raise ApiError(422, "bad_split", "split is train or valid")
    off = _staff_offering(db, p, offering_id)
    audit(db, request, p, "assistant.export_training_set", "offering", off.id, split=split)
    db.commit()
    return Response(doubts.training_set(db, off.current_version_id, split), media_type="application/x-ndjson",
                    headers={"content-disposition": f'attachment; filename="{split or "all"}.jsonl"'})


@router.get("/admin/slm")
def admin_slm(offering_id: uuid.UUID | None = None, db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator"))):
    """The SLM tab: the local model, the paid model's mode, the training data for a class, and the training settings."""
    from app import papercheck, slm
    out = {"local": slm.status(), "ai_mode": aiconfig.get(db, p.tenant_id).mode,
           "parameters": [{"name": n, "value": v, "meaning": m} for n, v, m in slm.PARAMETERS]}
    if offering_id:
        off = _staff_offering(db, p, offering_id)
        t = doubts.training_counts(db, off.current_version_id)
        steps = max(30, 3 * round(0.9 * t["pairs"]) // 2)
        out |= {"training": t, "steps": steps, "command": slm.command(steps)}
        out["stats"] = {"usage": slm.usage(db, p.tenant_id), "material": slm.material(db, off.current_version_id), "run": slm.training(),
                        "learners": doubts.learning(db, off.id, off.current_version_id)["students"], "slips": slm.slips(db, off.current_version_id),
                        "paper": papercheck.summary(db, off.current_version_id)}
        run = slm.training()
        vid = off.current_version_id
        out["stats"] |= {"behaviour": slm.behaviour(db, vid, off.id), "teaching": slm.teaching(db, p.tenant_id, vid, off.id),
                         "areas": slm.areas(db, vid, (run["runs"] or [None])[-1])}
    return out


def _names(db: Session, user_id) -> list[str]:
    u = db.get(User, user_id) if user_id else None
    return [u.display_name, *u.display_name.split(), u.email, u.email.split("@")[0]] if u else []


@router.post("/faculty/doubts/{doubt_id}/answer")
def faculty_answer(doubt_id: uuid.UUID, body: FacultyAnswerIn, request: Request, db: Session = Depends(get_db),
                   p: Principal = Depends(current_principal)):
    d, staff = _get(db, p, doubt_id)
    if not staff:
        raise not_found("doubt")
    d.messages = [*d.messages, {"role": "faculty", "text": body.text, "source": "faculty", "citations": [], "at": datetime.now(UTC).isoformat()}]
    d.status, d.updated_at = "answered", datetime.now(UTC)
    flag_modified(d, "messages")
    faq_id = None
    if body.publish_question:
        if not doubts.deidentified(body.publish_question, _names(db, d.user_id)) or not doubts.deidentified(body.text, _names(db, d.user_id)):
            raise ApiError(422, "not_deidentified", "Remove the learner's name, email or roll number before sharing")
        f = Faq(tenant_id=d.tenant_id, version_id=d.version_id, node_id=d.node_id, language=d.language, question=body.publish_question, answer=body.text,
                citations=[], origin="faculty", status="approved", supported=True, approved_by=p.id, created_at=datetime.now(UTC))
        db.add(f)
        db.flush()
        faq_id = str(f.id)
    audit(db, request, p, "doubt.answer", "doubt", d.id, published_faq=faq_id)
    db.commit()
    return _view(d, True, db) | {"faq_id": faq_id}


@router.post("/faculty/faqs/{faq_id}/approve")
def approve_faq(faq_id: uuid.UUID, body: ApproveIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    f = db.get(Faq, faq_id)
    if f is None or f.tenant_id != p.tenant_id:
        raise not_found("faq")
    v = db.get(CourseVersion, f.version_id)
    offs = list(db.scalars(select(Offering).where(Offering.course_id == v.course_id)))
    if not any(p.staff_for_offering(o, "faculty", "coordinator", "admin") for o in offs):
        raise not_found("faq")
    if f.status != "draft":
        raise ApiError(409, "not_draft", "Only drafts can be approved")
    if not f.supported or not f.citations:
        raise ApiError(422, "unsupported_answer", "An answer without supporting course passages cannot be shared")
    if not doubts.deidentified(body.question, _names(db, f.owner_id)) or not doubts.deidentified(body.answer, _names(db, f.owner_id)):
        raise ApiError(422, "not_deidentified", "Remove the learner's name, email or roll number before sharing")
    f.question, f.answer, f.status, f.owner_id, f.approved_by = body.question, body.answer, "approved", None, p.id
    audit(db, request, p, "faq.approve", "faq", f.id)
    db.commit()
    return {"id": str(f.id), "status": f.status}

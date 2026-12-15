"""Step 21: assignments and labs. Learner code runs only in the isolated runner; hidden checks are redacted for learners;
grades are criterion-level, set by faculty, and corrections after release keep their history. AI feedback is advisory."""
import hashlib
import io
import uuid
import zipfile
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import aiconfig, extraction, gateway, runner, storage, verify
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Assignment, CourseVersion, Grade, Offering, Rubric, Run, Submission, User
from app.routes.study import learner_version
from app.security import Principal, audit, current_principal, load_offering

router = APIRouter(tags=["assignments"])
FILE_TYPES = {"pdf", "docx", "xlsx", "csv", "txt", "png", "jpg"}
MAX_FILE_MB = 10


class DraftIn(BaseModel):
    offering_id: uuid.UUID
    text: str | None = Field(None, max_length=20000)
    answers: dict[str, str] | None = None


class RunIn(BaseModel):
    offering_id: uuid.UUID
    task_id: str = Field(max_length=40)
    query: str = Field(min_length=1, max_length=4000)


class CriterionIn(BaseModel):
    id: str
    score: float = Field(ge=0)
    comment: str = Field("", max_length=2000)


class AnnotationIn(BaseModel):
    criterion: str | None = None
    quote: str = Field("", max_length=1000)
    comment: str = Field(min_length=1, max_length=2000)


class GradeIn(BaseModel):
    criteria: list[CriterionIn]
    annotations: list[AnnotationIn] = []
    feedback: str = Field("", max_length=8000)
    release: bool = False
    allow_revision: bool = False
    reason: str | None = Field(None, max_length=500)  # required to change a released grade


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- shared views
def _criteria(db: Session, a: Assignment) -> list[dict]:
    r = db.get(Rubric, a.rubric_id) if a.rubric_id else None
    return r.criteria if r else []


def _task_view(t: dict, staff: bool) -> dict:
    groups = [{"id": g["id"], "label": g["label"], "visible": g["visible"]} | ({"setup": g["setup"]} if staff or g["visible"] else {}) for g in t["groups"]]
    return {"id": t["id"], "prompt": t["prompt"], "schema": t.get("schema"), "groups": groups} | ({"expected_query": t["expected_query"]} if staff else {})


def _run_view(r: Run, staff: bool) -> dict:
    groups = r.groups if staff else [g if g["visible"] else {"id": g["id"], "label": g["label"], "visible": False, "passed": g["passed"]} for g in r.groups]
    return {"id": str(r.id), "task_id": r.task_id, "status": r.status, "groups": groups, "remediation": r.remediation, "ms": r.ms, "final": r.final,
            "query": r.query, "at": r.created_at.isoformat()}


def _grade_view(g: Grade | None, staff: bool) -> dict | None:
    if g is None or (not staff and g.status != "released"):
        return None
    return {"criteria": g.criteria, "annotations": g.annotations, "feedback": g.feedback, "total": g.total, "out_of": g.out_of, "status": g.status,
            "history": g.history if staff else [{"total": h["total"], "previous": h["previous"], "reason": h["reason"], "at": h["at"]} for h in g.history],
            "updated_at": g.updated_at.isoformat()}


def _sub_view(db: Session, s: Submission, staff: bool = False) -> dict:
    runs = db.scalars(select(Run).where(Run.submission_id == s.id).order_by(Run.created_at.desc()).limit(30))
    out = {"id": str(s.id), "revision": s.revision, "status": s.status, "text": s.text, "answers": s.answers,
           "files": [{k: f[k] for k in ("id", "name", "size", "content_type")} for f in s.files], "ai_feedback": s.ai_feedback,
           "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None, "updated_at": s.updated_at.isoformat(),
           "runs": [_run_view(r, staff) for r in runs], "grade": _grade_view(db.scalar(select(Grade).where(Grade.submission_id == s.id)), staff)}
    if staff:
        u = db.get(User, s.user_id)
        out["learner"] = {"id": str(u.id), "name": u.display_name}
    return out


# ---------------------------------------------------------------- learner
def _learner_assignment(db: Session, p: Principal, offering_id, assignment_id) -> tuple[Offering, Assignment]:
    off, enr = load_offering(db, p, offering_id)
    if enr is None:
        raise ApiError(403, "learners_only", "Only enrolled learners submit work")
    _, vid = learner_version(db, p, offering_id)
    a = db.get(Assignment, assignment_id)
    if a is None or a.version_id != vid:
        raise not_found("assignment")
    return off, a


def _mine(db: Session, p: Principal, a: Assignment, off: Offering) -> list[Submission]:
    return list(db.scalars(select(Submission).where(Submission.assignment_id == a.id, Submission.user_id == p.id, Submission.offering_id == off.id)
                           .order_by(Submission.revision)))


@router.get("/offerings/{offering_id}/assignments")
def list_assignments(offering_id: uuid.UUID, kind: str | None = None, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    q = select(Assignment).where(Assignment.version_id == vid).order_by(Assignment.external_id)  # author order: A-M1, A-M2, …
    q = q.where(Assignment.kind == "lab") if kind == "lab" else q.where(Assignment.kind != "lab") if kind == "work" else q
    out = []
    for a in db.scalars(q):
        subs = _mine(db, p, a, off)
        last = subs[-1] if subs else None
        g = _grade_view(db.scalar(select(Grade).where(Grade.submission_id == last.id)), False) if last else None
        out.append({"id": str(a.id), "title": a.title, "kind": a.kind, "node_ids": a.node_ids, "status": last.status if last else "not_started",
                    "revision": last.revision if last else 0, "grade": {"total": g["total"], "out_of": g["out_of"]} if g else None, "is_demo": a.is_demo})
    return {"runner": runner.status() if any(x["kind"] == "lab" for x in out) else None, "items": out}


@router.get("/assignments/{assignment_id}")
def get_assignment(assignment_id: uuid.UUID, offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, a = _learner_assignment(db, p, offering_id, assignment_id)
    subs = _mine(db, p, a, off)
    last = subs[-1] if subs else None
    can_revise = bool(last and last.status in ("returned", "graded") and last.revision <= a.max_revisions)
    return {"id": str(a.id), "title": a.title, "kind": a.kind, "brief": a.brief, "node_ids": a.node_ids, "criteria": _criteria(db, a),
            "settings": {k: a.settings.get(k) for k in ("ai_feedback", "viva", "file_types", "max_files")}
            | {"ai_on": aiconfig.get(db, p.tenant_id).mode != "off"},
            "max_revisions": a.max_revisions, "is_demo": a.is_demo, "tasks": [_task_view(t, False) for t in a.lab.get("tasks", [])],
            "runner": runner.status() if a.kind == "lab" else None, "submissions": [_sub_view(db, s) for s in subs], "can_revise": can_revise}


def _draft(db: Session, p: Principal, a: Assignment, off: Offering) -> Submission:
    subs = _mine(db, p, a, off)
    if subs and subs[-1].status == "draft":
        return subs[-1]
    if subs and subs[-1].status == "submitted":
        raise ApiError(409, "already_submitted", "This work is with your teacher")
    if subs and not (subs[-1].status in ("returned", "graded") and subs[-1].revision <= a.max_revisions):
        raise ApiError(409, "no_revisions_left", "No more revisions are allowed for this work")
    prev = subs[-1] if subs else None
    now = _now()
    s = Submission(tenant_id=p.tenant_id, assignment_id=a.id, user_id=p.id, offering_id=off.id, revision=(prev.revision + 1) if prev else 1,
                   status="draft", text=prev.text if prev else "", answers=dict(prev.answers) if prev else {}, files=list(prev.files) if prev else [],
                   created_at=now, updated_at=now)
    db.add(s)
    db.flush()
    return s


@router.put("/assignments/{assignment_id}/draft")
def save_draft(assignment_id: uuid.UUID, body: DraftIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, a = _learner_assignment(db, p, body.offering_id, assignment_id)
    s = _draft(db, p, a, off)
    if body.text is not None:
        s.text = body.text
    if body.answers is not None:
        tasks = {t["id"] for t in a.lab.get("tasks", [])}
        if not set(body.answers) <= tasks or any(len(v) > 4000 for v in body.answers.values()):
            raise ApiError(422, "unknown_task", "Answers must be for this lab's tasks")
        s.answers = body.answers
    s.updated_at = _now()
    db.commit()
    return _sub_view(db, s)


def _owned_sub(db: Session, p: Principal, sub_id) -> Submission:
    s = db.get(Submission, sub_id)
    if s is None or s.tenant_id != p.tenant_id or s.user_id != p.id:
        raise not_found("submission")
    return s


def _kind_of(data: bytes, name: str) -> str | None:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png" if ext == "png" else None
    if data[:3] == b"\xff\xd8\xff":
        return "jpg" if ext in ("jpg", "jpeg") else None
    if data[:4] == b"PK\x03\x04" and ext == "xlsx":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            ok = "xl/workbook.xml" in z.namelist() and not any(n.lower().endswith("vbaproject.bin") for n in z.namelist())
            return "xlsx" if ok and sum(i.file_size for i in z.infolist()) <= extraction.MAX_UNZIPPED else None
        except zipfile.BadZipFile:
            return None
    try:
        k = extraction.sniff(data, name)
    except extraction.Unsafe:
        return None
    if k == "text":
        return ext if ext in ("csv", "txt") else None
    return k if k in ("pdf", "docx") and ext == k else None


@router.post("/submissions/{submission_id}/files")
async def upload_file(submission_id: uuid.UUID, file: UploadFile = File(...), db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _owned_sub(db, p, submission_id)
    if s.status != "draft":
        raise ApiError(409, "not_draft", "Files can only be added to a draft")
    a = db.get(Assignment, s.assignment_id)
    allowed = set(a.settings.get("file_types") or []) & FILE_TYPES
    if not allowed:
        raise ApiError(422, "files_not_accepted", "This work does not take file uploads")
    if len(s.files) >= int(a.settings.get("max_files", 3)):
        raise ApiError(422, "too_many_files", "Remove a file before adding another")
    data = await file.read(MAX_FILE_MB * 1024 * 1024 + 1)
    if len(data) > MAX_FILE_MB * 1024 * 1024:
        raise ApiError(413, "payload_too_large", f"Files are limited to {MAX_FILE_MB} MB")
    name = (file.filename or "upload")[:200]
    kind = _kind_of(data, name) if data else None
    if kind not in allowed:
        raise ApiError(422, "file_type", f"Upload one of: {', '.join(sorted(allowed))}. The file's content must match its extension.")
    fid = str(uuid.uuid4())
    key = storage.put(f"{p.tenant_id}/submissions/{s.id}/{fid}", data)
    s.files = [*s.files, {"id": fid, "key": key, "name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                          "content_type": (file.content_type or "application/octet-stream")[:100]}]
    s.updated_at = _now()
    db.commit()
    return _sub_view(db, s)


@router.delete("/submissions/{submission_id}/files/{file_id}")
def delete_file(submission_id: uuid.UUID, file_id: str, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _owned_sub(db, p, submission_id)
    if s.status != "draft":
        raise ApiError(409, "not_draft", "Files can only be removed from a draft")
    s.files = [f for f in s.files if f["id"] != file_id]
    db.commit()
    return _sub_view(db, s)


def _staff_can(db: Session, p: Principal, s: Submission, *roles) -> bool:
    off = db.get(Offering, s.offering_id)
    return s.status != "draft" and p.staff_for_offering(off, *(roles or ("faculty", "coordinator", "admin", "auditor")))


@router.get("/submissions/{submission_id}/files/{file_id}")
def download(submission_id: uuid.UUID, file_id: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = db.get(Submission, submission_id)
    if s is None or s.tenant_id != p.tenant_id or not (s.user_id == p.id or _staff_can(db, p, s)):
        raise not_found("file")
    f = next((f for f in s.files if f["id"] == file_id), None)
    if f is None:
        raise not_found("file")
    if s.user_id != p.id:
        audit(db, request, p, "evidence.access", "submission", s.id, file=f["name"])
        db.commit()
    safe = "".join(c for c in f["name"] if c.isalnum() or c in "._- ") or "file"
    return RawResponse(storage.get(f["key"]), media_type="application/octet-stream",
                       headers={"content-disposition": f'attachment; filename="{safe}"', "x-content-type-options": "nosniff"})


def run_task(db: Session, a: Assignment, task: dict, query: str) -> dict:
    """Run one query against every check group in the isolated runner. Reference results come from staff-verified queries."""
    groups, remediation, ms = [], [], 0
    for g in task["groups"]:
        r = runner.sql(g["setup"], query, timeout_ms=2000)
        ms += int(r.get("ms") or 0)
        want = [list(x) for x in verify.sql(g["setup"], task["expected_query"])]
        norm = lambda rows: sorted(tuple(str(c) for c in row) for row in rows)  # noqa: E731
        passed = bool(r.get("ok")) and norm(r.get("rows", [])) == norm(want)
        res = {"id": g["id"], "label": g["label"], "visible": g["visible"], "passed": passed}
        if r.get("ok"):
            res |= {"rows": r["rows"][:20], "columns": r.get("columns"), "expected_rows": len(want), "got_rows": len(r["rows"])}
        else:
            res |= {"error": r.get("error"), "code": r.get("code")}
        groups.append(res)
        if not passed and g.get("remediation") and g["remediation"] not in remediation:
            remediation.append(g["remediation"])
    codes = {g.get("code") for g in groups}
    status = "passed" if all(g["passed"] for g in groups) else "timeout" if "timeout" in codes else "error" if codes - {None} else "failed"
    return {"groups": groups, "remediation": remediation, "status": status, "ms": ms}


@router.post("/assignments/{assignment_id}/runs")
def run(assignment_id: uuid.UUID, body: RunIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, a = _learner_assignment(db, p, body.offering_id, assignment_id)
    task = next((t for t in a.lab.get("tasks", []) if t["id"] == body.task_id), None)
    if a.kind != "lab" or task is None:
        raise not_found("task")
    try:
        res = run_task(db, a, task, body.query)
    except runner.RunnerUnavailable as e:
        raise ApiError(503, "runner_unavailable", f"{e} Your work is saved; try running again later.")
    s = _draft(db, p, a, off)
    s.answers = {**s.answers, body.task_id: body.query}
    r = Run(tenant_id=p.tenant_id, user_id=p.id, assignment_id=a.id, submission_id=s.id, task_id=body.task_id, query=body.query, created_at=_now(), **res)
    db.add(r)
    db.commit()
    return _run_view(r, False)


@router.post("/submissions/{submission_id}/submit")
def submit(submission_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _owned_sub(db, p, submission_id)
    db.refresh(s, with_for_update=True)
    if s.status != "draft":
        return _sub_view(db, s)
    a = db.get(Assignment, s.assignment_id)
    if a.kind == "lab":
        tasks = a.lab.get("tasks", [])
        if any(not (s.answers.get(t["id"]) or "").strip() for t in tasks):
            raise ApiError(422, "incomplete", "Answer every task before submitting")
        try:
            for t in tasks:
                db.add(Run(tenant_id=s.tenant_id, user_id=p.id, assignment_id=a.id, submission_id=s.id, task_id=t["id"], query=s.answers[t["id"]],
                           final=True, created_at=_now(), **run_task(db, a, t, s.answers[t["id"]])))
        except runner.RunnerUnavailable as e:
            raise ApiError(503, "runner_unavailable", f"{e} Your work is saved; submit again when checking is back.")
    elif not s.text.strip() and not s.files:
        raise ApiError(422, "empty", "Write your answer or attach a file before submitting")
    s.status, s.submitted_at, s.updated_at = "submitted", _now(), _now()
    db.commit()
    return _sub_view(db, s)


@router.post("/submissions/{submission_id}/ai-feedback")
def ai_feedback(submission_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Advisory coaching on the learner's own work: never a mark, never seen as a grade."""
    s = _owned_sub(db, p, submission_id)
    a = db.get(Assignment, s.assignment_id)
    if not a.settings.get("ai_feedback"):
        raise ApiError(403, "ai_feedback_off", "Your teacher has not turned on AI feedback for this work")
    spans = [{"id": "brief", "text": a.brief}, {"id": "rubric", "text": str(_criteria(db, a))}]
    try:
        key = f"fb:{s.id}:{hashlib.sha256(s.text.encode()).hexdigest()[:16]}"
        course_id = db.scalar(select(CourseVersion.course_id).where(CourseVersion.id == a.version_id))
        r = gateway.generate(db, tenant_id=s.tenant_id, template="feedback", purpose="assignment:feedback", course_id=course_id, spans=spans,
                             inputs={"submission": s.text[:6000], "criteria": _criteria(db, a)}, idempotency_key=key, user_id=s.user_id)
    except gateway.AiUnavailable as e:
        db.commit()
        raise ApiError(503, "ai_unavailable", f"{e}. Your teacher's feedback is unaffected.")
    s.ai_feedback = {"advisory": True, "data": r.data, "status": r.status, "at": _now().isoformat()}
    db.commit()
    return _sub_view(db, s)


# ---------------------------------------------------------------- faculty
def _staff_off(db: Session, p: Principal, offering_id, *roles) -> Offering:
    off = db.get(Offering, offering_id)
    if off is None or off.tenant_id != p.tenant_id or not p.staff_for_offering(off, *roles):
        raise not_found("offering")
    return off


@router.get("/faculty/grading")
def grading_queue(offering_id: uuid.UUID, status: str = "submitted", db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off = _staff_off(db, p, offering_id, "faculty", "coordinator", "admin", "auditor")
    q = select(Submission).where(Submission.offering_id == off.id, Submission.status != "draft")
    if status:
        q = q.where(Submission.status == status)
    out = []
    for s in db.scalars(q.order_by(Submission.submitted_at)):
        a = db.get(Assignment, s.assignment_id)
        u = db.get(User, s.user_id)
        out.append({"id": str(s.id), "assignment": a.title, "kind": a.kind, "learner": u.display_name, "revision": s.revision, "status": s.status,
                    "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None})
    return out


def _staff_sub(db: Session, p: Principal, sub_id, *roles) -> Submission:
    s = db.get(Submission, sub_id)
    if s is None or s.tenant_id != p.tenant_id or not _staff_can(db, p, s, *roles):
        raise not_found("submission")
    return s


def suggested(db: Session, a: Assignment, s: Submission) -> dict[str, float]:
    """Lab criteria linked to a task: max × share of check groups passed in the final run. A suggestion; faculty decide."""
    final = {r.task_id: r for r in db.scalars(select(Run).where(Run.submission_id == s.id, Run.final.is_(True)))}
    out = {}
    for c in _criteria(db, a):
        r = final.get(c.get("task"))
        if r and r.groups:
            out[c["id"]] = round(c["max"] * sum(g["passed"] for g in r.groups) / len(r.groups), 2)
    return out


@router.get("/faculty/submissions/{submission_id}")
def staff_submission(submission_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _staff_sub(db, p, submission_id)
    a = db.get(Assignment, s.assignment_id)
    audit(db, request, p, "evidence.access", "submission", s.id)
    db.commit()
    earlier = db.scalars(select(Submission).where(Submission.assignment_id == a.id, Submission.user_id == s.user_id, Submission.offering_id == s.offering_id,
                                                  Submission.revision < s.revision).order_by(Submission.revision))
    return _sub_view(db, s, staff=True) | {"assignment": {"id": str(a.id), "title": a.title, "kind": a.kind, "brief": a.brief, "criteria": _criteria(db, a),
                                                         "tasks": [_task_view(t, True) for t in a.lab.get("tasks", [])], "viva": bool(a.settings.get("viva"))},
                                          "suggested": suggested(db, a, s), "earlier": [_sub_view(db, e, staff=True) for e in earlier]}


@router.put("/faculty/submissions/{submission_id}/grade")
def grade(submission_id: uuid.UUID, body: GradeIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    s = _staff_sub(db, p, submission_id, "faculty", "coordinator", "admin")
    a = db.get(Assignment, s.assignment_id)
    crit = {c["id"]: c for c in _criteria(db, a)}
    if {c.id for c in body.criteria} != set(crit):
        raise ApiError(422, "criteria_mismatch", "Score every rubric criterion once")
    for c in body.criteria:
        if c.score > crit[c.id]["max"]:
            raise ApiError(422, "score_too_high", f"{crit[c.id]['text']}: at most {crit[c.id]['max']}")
    if any(x.criterion and x.criterion not in crit for x in body.annotations):
        raise ApiError(422, "criteria_mismatch", "Annotations must refer to rubric criteria")
    total = round(sum(c.score for c in body.criteria), 2)
    g = db.scalar(select(Grade).where(Grade.submission_id == s.id))
    if g is None:
        g = Grade(tenant_id=s.tenant_id, submission_id=s.id, updated_at=_now())
        db.add(g)
    elif g.status == "released" and total != g.total:
        if not (body.reason or "").strip():
            raise ApiError(422, "reason_required", "Give a reason to change a released grade")
        g.history = [*g.history, {"total": total, "previous": g.total, "by": str(p.id), "reason": body.reason, "at": _now().isoformat()}]
        audit(db, request, p, "grade.correct", "submission", s.id, previous=g.total, total=total, reason=body.reason)
    g.criteria = [{"id": c.id, "score": c.score, "max": crit[c.id]["max"], "comment": c.comment} for c in body.criteria]
    g.annotations = [x.model_dump() for x in body.annotations]
    g.feedback, g.total, g.out_of, g.graded_by, g.updated_at = body.feedback, total, sum(c["max"] for c in crit.values()), p.id, _now()
    if body.release or g.status == "released":
        g.status = "released"
        s.status = "returned" if body.allow_revision and s.revision <= a.max_revisions else "graded"
    audit(db, request, p, "grade.save", "submission", s.id, total=total, released=g.status == "released")
    db.commit()
    return _sub_view(db, s, staff=True)

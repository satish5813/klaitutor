import hashlib
import logging
import uuid

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import aiconfig, extraction, handout, jobs, storage
from app.config import settings
from app.db import get_db
from app.errors import ApiError, forbidden, not_found
from app.models import Course, CourseVersion, Job, Outcome, SourceDocument, SourcePage
from app.security import Principal, audit, require_staff

log = logging.getLogger("app.courses")
router = APIRouter(tags=["courses"])
KINDS = ("handout", "syllabus", "slm", "notes", "book", "pptx", "lab", "rubric", "past_paper", "other")
RIGHTS = ("owned", "licensed", "open", "permission_pending", "unknown")


def can_write(p: Principal) -> bool:
    return p.tenant_role("admin", "coordinator")


def load_course(db: Session, p: Principal, course_id: uuid.UUID, write: bool = False) -> Course:
    c = db.get(Course, course_id)
    if not c or c.tenant_id != p.tenant_id:
        raise not_found("course")
    if write and not can_write(p):
        raise forbidden()
    return c


def load_version(db: Session, p: Principal, version_id: uuid.UUID, write: bool = False) -> CourseVersion:
    v = db.get(CourseVersion, version_id)
    if not v or v.tenant_id != p.tenant_id:
        raise not_found("version")
    if write:
        if not can_write(p):
            raise forbidden()
        if v.status != "draft":
            raise ApiError(409, "version_frozen", "Published releases are frozen. Create a new draft version to edit.")
    return v


class OutcomeIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    text: str = Field(default="", max_length=2000)
    target_btl: int | None = Field(default=None, ge=1, le=6)
    pos: list[str] = Field(default_factory=list, max_length=20)  # PO/PSO codes the handout maps this CO to


class CourseIn(BaseModel):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9\-_.]+$")
    title: str = Field(min_length=2, max_length=300)
    credits: float | None = Field(default=None, ge=0, le=40)
    ltps: str | None = Field(default=None, max_length=40, pattern=r"^[0-9]+(-[0-9]+){0,3}$")
    weeks: int | None = Field(default=None, ge=1, le=52)
    language: str = Field(default="en", pattern="^(en|te)$")
    discipline: str = Field(default="general", max_length=80)
    outcomes: list[OutcomeIn] = Field(default_factory=list, max_length=30)
    assessment: dict = Field(default_factory=dict)
    prerequisite: str = Field(default="", max_length=300)
    from_handout: bool = False


def course_out(db: Session, c: Course) -> dict:
    versions = list(db.scalars(select(CourseVersion).where(CourseVersion.course_id == c.id).order_by(CourseVersion.number)))
    return {"id": str(c.id), "code": c.code, "title": c.title, "credits": c.credits, "ltps": c.ltps, "weeks": c.weeks,
            "language": c.language, "discipline": c.discipline, "settings": c.settings,
            "versions": [{"id": str(v.id), "number": v.number, "status": v.status, "label": v.label, "is_demo": v.is_demo,
                          "published_at": v.published_at.isoformat() if v.published_at else None} for v in versions]}


@router.post("/courses", status_code=201)
def create_course(body: CourseIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    if not can_write(p):
        raise forbidden()
    c = Course(tenant_id=p.tenant_id, code=body.code.upper(), title=body.title, credits=body.credits, ltps=body.ltps,
               weeks=body.weeks, language=body.language, discipline=body.discipline,
               settings={"assessment": body.assessment, **({"prerequisite": body.prerequisite} if body.prerequisite else {})})
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        raise ApiError(409, "course_code_exists", f"Course code {body.code.upper()} already exists in this institution")
    v = CourseVersion(tenant_id=p.tenant_id, course_id=c.id, number=1, status="draft", label="Draft 1")
    db.add(v)
    db.flush()
    for o in body.outcomes:
        db.add(Outcome(tenant_id=p.tenant_id, version_id=v.id, kind="CO", code=o.code, text=o.text,
                       target_btl=o.target_btl, source=("read from the handout" if body.from_handout else "entered in course wizard")
                       + (f"; handout maps it to {', '.join(o.pos)}" if o.pos else "")))
    audit(db, request, p, "course.create", "course", c.id, code=c.code)
    db.commit()
    return course_out(db, c)


@router.post("/courses/handout-preview")
async def handout_preview(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Read course details from the handout PDF before the course exists. Nothing is saved: the form shows what was
    found (with page) for staff to check, and the same file is attached as the handout when the course is created."""
    if not can_write(p):
        raise forbidden()
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ApiError(413, "payload_too_large", f"Files are limited to {settings.max_upload_mb} MB")
    if not data:
        raise ApiError(422, "empty_file", "The file is empty")
    name = (file.filename or "upload")[:255]
    try:
        pages, flags = extraction.extract(data, extraction.sniff(data, name), ocr_limit=8)  # the details are on the first pages
    except extraction.Unsafe as e:
        raise ApiError(422, "unsafe_file", f"This file cannot be read safely: {e}")
    if not any(pg["text"].strip() for pg in pages):
        scanned = sum("low_text_scan" in pg["flags"] for pg in pages)
        log.info("handout-preview no text: file=%s bytes=%d pages=%d scanned=%d flags=%s", name, len(data), len(pages), scanned, flags)
        if "password_protected" in flags:
            raise ApiError(422, "password_protected", f"{name} is password-protected. Save an unprotected copy (or print it to PDF) and upload that.")
        if "unreadable_pdf" in flags:
            raise ApiError(422, "unreadable_pdf", f"{name} could not be opened as a PDF. Re-download or re-save it and try again.")
        if scanned:
            why = "text recognition (OCR) is not installed here" if not extraction.ocr_available() else "text recognition could not read it"
            raise ApiError(422, "scanned_pdf", f"{name} is scanned pictures ({scanned} of {len(pages)} pages), not text, and {why}. "
                           "Upload the text PDF or the saved course page (HTML), or type the details below.",
                           {"pages": len(pages), "scanned_pages": scanned})
        if pages and all("blank_page" in pg["flags"] for pg in pages):
            raise ApiError(422, "blank_pdf", f"{name} is empty: its {len(pages)} page(s) have no text and no pictures ({len(data):,} bytes). It was probably "
                           "saved before the page finished loading. Open the course page, wait until it shows fully, then save it as a web page "
                           "(Safari: File → Save As → Format: Page Source; Chrome: Save page as → Webpage, HTML only) and upload that .html file, "
                           "or print it to PDF again and check the PDF shows the text before uploading.")
        raise ApiError(422, "no_text", f"No text could be read from {name} ({len(pages)} pages). Upload the text PDF or the saved course page.")
    got = handout.read(pages)
    got["ai_used"] = aiconfig.get(db, p.tenant_id).mode != "off" and handout.fill_with_ai(db, p.tenant_id, pages, got)
    got["pages"] = len(pages)
    if got.get("code") and (old := db.scalar(select(Course).where(Course.tenant_id == p.tenant_id, Course.code == got["code"]))):
        got["existing_course_id"] = str(old.id)
    db.commit()  # keeps the usage record if the model was called
    return got


@router.get("/courses")
def list_courses(db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    return [course_out(db, c) for c in db.scalars(select(Course).where(Course.tenant_id == p.tenant_id).order_by(Course.code))]


class HideIn(BaseModel):
    hidden: bool


@router.post("/courses/{course_id}/hide")
def hide_course(course_id: uuid.UUID, body: HideIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Hide a course from the staff course lists (Home, Courses) or bring it back. Nothing is deleted; enrolled students keep access."""
    if not can_write(p):
        raise forbidden()
    c = load_course(db, p, course_id)
    c.settings = {**(c.settings or {}), "hidden": body.hidden}
    audit(db, request, p, "course.hide" if body.hidden else "course.unhide", "course", c.id, code=c.code)
    db.commit()
    return course_out(db, c)


@router.get("/versions/{version_id}/steps")
def version_steps(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """The six course steps with done / to do and the next action, for the course page and Home."""
    from app import workflow
    return workflow.steps(db, load_version(db, p, version_id))


@router.get("/courses/{course_id}")
def get_course(course_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    return course_out(db, load_course(db, p, course_id))


def doc_out(d: SourceDocument, pages: list[SourcePage] | None = None, job: Job | None = None) -> dict:
    out = {"id": str(d.id), "kind": d.kind, "filename": d.filename, "size_bytes": d.size_bytes, "sha256": d.sha256,
           "rights": d.rights, "rights_note": d.rights_note, "status": d.status, "flags": d.flags, "version_no": d.version_no,
           "reused_from": str(d.reused_from_id) if d.reused_from_id else None,
           "created_at": d.created_at.isoformat() if d.created_at else None}
    if pages is not None:
        out["pages"] = [{"page_no": pg.page_no, "text": pg.text, "corrected_text": pg.corrected_text, "method": pg.method,
                         "flags": pg.flags, "tables": pg.tables} for pg in pages]
    if job is not None:
        out["job"] = jobs.job_out(job)
    return out


@router.post("/courses/{course_id}/sources", status_code=201)
async def upload_source(course_id: uuid.UUID, request: Request, file: UploadFile = File(...), kind: str = Form(...),
                        rights: str = Form(...), rights_note: str = Form(""), db: Session = Depends(get_db),
                        p: Principal = Depends(require_staff)):
    c = load_course(db, p, course_id, write=True)
    if kind not in KINDS or rights not in RIGHTS:
        raise ApiError(422, "invalid_input", f"kind must be one of {KINDS}; rights one of {RIGHTS}")
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ApiError(413, "payload_too_large", f"Files are limited to {settings.max_upload_mb} MB")
    if not data:
        raise ApiError(422, "empty_file", "The file is empty")
    sha = hashlib.sha256(data).hexdigest()
    filename = (file.filename or "upload")[:255]
    prior_versions = db.scalar(select(func.count()).select_from(SourceDocument).where(
        SourceDocument.course_id == c.id, SourceDocument.filename == filename)) or 0
    doc = SourceDocument(tenant_id=p.tenant_id, course_id=c.id, kind=kind, filename=filename,
                         content_type=(file.content_type or "application/octet-stream")[:100], size_bytes=len(data),
                         sha256=sha, rights=rights, rights_note=rights_note[:2000], uploaded_by=p.id,
                         version_no=prior_versions + 1)
    db.add(doc)
    db.flush()
    try:
        extraction.sniff(data, filename)
    except extraction.Unsafe as e:
        doc.status, doc.flags = "quarantined", [f"quarantined:{e}"]
        audit(db, request, p, "source.quarantine", "source_document", doc.id, reason=str(e))
        db.commit()
        return doc_out(doc)
    prior = db.scalar(select(SourceDocument).where(
        SourceDocument.tenant_id == p.tenant_id, SourceDocument.sha256 == sha, SourceDocument.id != doc.id,
        SourceDocument.status.in_(("extracted", "needs_review")), SourceDocument.reused_from_id.is_(None)))
    job = None
    if prior:  # same bytes already extracted: reuse instead of re-running extraction
        for pg in db.scalars(select(SourcePage).where(SourcePage.document_id == prior.id)):
            db.add(SourcePage(tenant_id=p.tenant_id, document_id=doc.id, page_no=pg.page_no, text=pg.text,
                              method=pg.method, flags=pg.flags, tables=pg.tables))
        doc.status, doc.reused_from_id = prior.status, prior.id
        doc.flags = list(prior.flags)
        doc.storage_key = prior.storage_key
    else:
        doc.storage_key = storage.put(f"{p.tenant_id}/sources/{sha}", data)
        job = jobs.enqueue(db, p.tenant_id, "extract_source", {"document_id": str(doc.id)}, key=f"extract:{doc.id}",
                           user_id=p.id)
    audit(db, request, p, "source.upload", "source_document", doc.id, kind=kind, rights=rights, reused=bool(prior))
    db.commit()
    if job:
        jobs.dispatch(job.id)
        db.refresh(doc)
        db.refresh(job)
    return doc_out(doc, job=job)


@jobs.handler("extract_source")
def _extract(db: Session, job: Job) -> dict:
    doc = db.get(SourceDocument, uuid.UUID(job.payload["document_id"]))
    if db.scalar(select(func.count()).select_from(SourcePage).where(SourcePage.document_id == doc.id)):
        return {"pages": "already extracted"}  # idempotent on retry
    course = db.get(Course, doc.course_id)
    data = storage.get(doc.storage_key)
    kind = extraction.sniff(data, doc.filename)
    pages, flags = extraction.extract(data, kind)
    flags += extraction.course_code_flags(pages, course.code)
    if pages and all("blank_page" in pg["flags"] for pg in pages):
        flags.append("all_pages_blank")
    for pg in pages:
        db.add(SourcePage(tenant_id=doc.tenant_id, document_id=doc.id, **pg))
    doc.flags = flags
    doc.status = "needs_review" if flags or any(pg["flags"] for pg in pages) else "extracted"
    return {"pages": len(pages), "flags": flags}


@router.get("/courses/{course_id}/sources")
def list_sources(course_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    c = load_course(db, p, course_id)
    return [doc_out(d) for d in db.scalars(select(SourceDocument).where(SourceDocument.course_id == c.id)
                                           .order_by(SourceDocument.created_at))]


def load_source(db: Session, p: Principal, source_id: uuid.UUID) -> SourceDocument:
    d = db.get(SourceDocument, source_id)
    if not d or d.tenant_id != p.tenant_id:
        raise not_found("source")
    return d


@router.get("/sources/{source_id}")
def get_source(source_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    d = load_source(db, p, source_id)
    pages = list(db.scalars(select(SourcePage).where(SourcePage.document_id == d.id).order_by(SourcePage.page_no)))
    return doc_out(d, pages)


class PageFix(BaseModel):
    corrected_text: str = Field(max_length=50_000)


@router.put("/sources/{source_id}/pages/{page_no}")
def correct_page(source_id: uuid.UUID, page_no: int, body: PageFix, request: Request, db: Session = Depends(get_db),
                 p: Principal = Depends(require_staff)):
    if not can_write(p):
        raise forbidden()
    d = load_source(db, p, source_id)
    pg = db.scalar(select(SourcePage).where(SourcePage.document_id == d.id, SourcePage.page_no == page_no))
    if not pg:
        raise not_found("page")
    pg.corrected_text = body.corrected_text
    audit(db, request, p, "source.page_correct", "source_document", d.id, page=page_no)
    db.commit()
    return {"page_no": page_no, "corrected_text": pg.corrected_text}


class ResolveIn(BaseModel):
    note: str = Field(min_length=3, max_length=1000)


@router.post("/sources/{source_id}/resolve")
def resolve_flags(source_id: uuid.UUID, body: ResolveIn, request: Request, db: Session = Depends(get_db),
                  p: Principal = Depends(require_staff)):
    """Staff explicitly accept a flagged source after review. Quarantined and password-protected files cannot be accepted."""
    if not can_write(p):
        raise forbidden()
    d = load_source(db, p, source_id)
    if d.status == "quarantined" or "password_protected" in d.flags:
        raise ApiError(409, "cannot_accept", "Upload an unlocked, supported copy instead")
    if d.status != "needs_review":
        raise ApiError(409, "nothing_to_resolve", "This source has no open review flags")
    d.status = "extracted"
    d.flags = [*d.flags, "reviewed"]
    audit(db, request, p, "source.resolve", "source_document", d.id, note=body.note)
    db.commit()
    return doc_out(d)


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    j = db.get(Job, job_id)
    if not j or j.tenant_id != p.tenant_id:
        raise not_found("job")
    return jobs.job_out(j)

"""In-app institution directory: staff provide students, faculty, classes and enrolments themselves (spreadsheet or
forms) instead of an ERP connection. Sheets are converted to an institution feed and then use the ERP preview/apply
endpoints with source 'spreadsheet', so conflicts, audit and idempotency are the same."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import sheets
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Course, Enrollment, Offering, OrgUnit, RoleAssignment, Term, User
from app.security import Principal, audit, require

router = APIRouter(tags=["directory"])
Kind = Literal["departments", "programmes", "students", "faculty", "classes", "enrolments"]


@router.get("/admin/directory/template/{kind}", response_class=PlainTextResponse)
def template(kind: Kind, p: Principal = Depends(require("admin", "coordinator", "auditor"))):
    return PlainTextResponse(sheets.template(kind), headers={"content-disposition": f'attachment; filename="{kind}-template.csv"'})


@router.post("/admin/directory/sheet")
async def read_sheet(request: Request, kind: Kind = Form(...), file: UploadFile = File(...),
                     p: Principal = Depends(require("admin", "coordinator"))):
    """Read a sheet into a feed for preview. Nothing is saved here."""
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ApiError(413, "payload_too_large", "Sheets are limited to 5 MB")
    try:
        feed, errors, rows = sheets.to_feed(kind, sheets.read(data, file.filename or "sheet.csv"))
    except sheets.SheetError as e:
        raise ApiError(422, "invalid_sheet", str(e))
    return {"kind": kind, "rows": rows, "errors": errors[:200], "error_count": len(errors), "feed": feed.model_dump()}


@router.get("/admin/classes")
def classes(db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator", "auditor"))):
    t = p.tenant_id
    counts = dict(db.execute(select(Enrollment.offering_id, func.count()).where(Enrollment.tenant_id == t, Enrollment.status == "active")
                             .group_by(Enrollment.offering_id)).all())
    teachers: dict = {}
    for ra, u in db.execute(select(RoleAssignment, User).join(User, User.id == RoleAssignment.user_id)
                            .where(RoleAssignment.tenant_id == t, RoleAssignment.role == "faculty", RoleAssignment.offering_id.is_not(None))):
        teachers.setdefault(ra.offering_id, []).append({"id": str(u.id), "name": u.display_name})
    rows = db.execute(select(Offering, Course, Term).join(Course, Course.id == Offering.course_id).outerjoin(Term, Term.id == Offering.term_id)
                      .where(Offering.tenant_id == t).order_by(Course.code, Offering.external_id)).all()
    return [{"id": str(o.id), "external_id": o.external_id, "title": o.title, "course_code": c.code, "course_title": c.title,
             "term": tm.external_id if tm else None, "learners": counts.get(o.id, 0), "faculty": teachers.get(o.id, []),
             "published": bool(o.current_version_id)} for o, c, tm in rows]


class WithdrawIn(BaseModel):
    user_id: uuid.UUID
    offering_id: uuid.UUID


@router.post("/admin/enrollments/withdraw")
def withdraw(body: WithdrawIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator"))):
    """Ends an enrolment without deleting it: learning history and evidence are kept."""
    e = db.scalar(select(Enrollment).where(Enrollment.tenant_id == p.tenant_id, Enrollment.user_id == body.user_id,
                                           Enrollment.offering_id == body.offering_id))
    if not e:
        raise not_found("enrolment")
    e.status = "withdrawn"
    audit(db, request, p, "enrollment.withdraw", "enrollment", e.id)
    db.commit()
    return {"id": str(e.id), "status": e.status}


# ---------------------------------------------------------------- departments and programmes
def _unit(db: Session, p: Principal, unit_id: uuid.UUID) -> OrgUnit:
    u = db.get(OrgUnit, unit_id)
    if not u or u.tenant_id != p.tenant_id or u.kind not in ("department", "programme"):
        raise not_found("department or programme")
    return u


def _people(db: Session, tid, kind: str) -> dict:
    col = User.profile[kind].astext
    return dict(db.execute(select(col, func.count()).where(User.tenant_id == tid, User.active.is_(True), col.is_not(None)).group_by(col)).all())


@router.get("/admin/units")
def units(db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator", "auditor"))):
    rows = list(db.scalars(select(OrgUnit).where(OrgUnit.tenant_id == p.tenant_id, OrgUnit.kind.in_(("department", "programme")))
                           .order_by(OrgUnit.kind, OrgUnit.external_id)))
    by_id = {u.id: u for u in rows}
    counts = {"department": _people(db, p.tenant_id, "department"), "programme": _people(db, p.tenant_id, "programme")}
    out = {"departments": [], "programmes": []}
    for u in rows:
        parent = by_id.get(u.parent_id)
        out[u.kind + "s"].append({"id": str(u.id), "code": u.external_id, "name": u.name, "people": counts[u.kind].get(u.external_id, 0),
                                  "department": parent.external_id if parent and u.kind == "programme" else None,
                                  "programmes": sum(1 for x in rows if x.parent_id == u.id)})
    return out


class UnitEdit(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    department_id: uuid.UUID | None = None  # programmes: move to another department


@router.put("/admin/units/{unit_id}")
def edit_unit(unit_id: uuid.UUID, body: UnitEdit, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    """Rename, or move a programme. The code stays: it is what people's records and sheets refer to."""
    u = _unit(db, p, unit_id)
    if body.name:
        u.name = body.name.strip()
    if body.department_id:
        if u.kind != "programme" or _unit(db, p, body.department_id).kind != "department":
            raise ApiError(422, "invalid_department", "Only a programme can be moved, and only into a department")
        u.parent_id = body.department_id
        for person in db.scalars(select(User).where(User.tenant_id == p.tenant_id, User.profile["programme"].astext == u.external_id)):
            person.profile = {**person.profile, "department": db.get(OrgUnit, body.department_id).external_id}
    audit(db, request, p, "org.unit_edit", "org_unit", u.id, name=u.name)
    db.commit()
    return {"id": str(u.id), "code": u.external_id, "name": u.name}


@router.delete("/admin/units/{unit_id}", status_code=204)
def delete_unit(unit_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    """Only an unused entry can be removed (a mistake); anything people, programmes or classes point to stays."""
    u = _unit(db, p, unit_id)
    used = (db.scalar(select(func.count()).select_from(User).where(User.tenant_id == p.tenant_id, User.profile[u.kind].astext == u.external_id))
            or db.scalar(select(func.count()).select_from(OrgUnit).where(OrgUnit.parent_id == u.id))
            or db.scalar(select(func.count()).select_from(Offering).where(Offering.cohort_id == u.id))
            or db.scalar(select(func.count()).select_from(RoleAssignment).where(RoleAssignment.cohort_id == u.id)))
    if used:
        raise ApiError(409, "unit_in_use", f"{u.external_id} is still used by people, programmes or classes; rename it instead")
    audit(db, request, p, "org.unit_delete", "org_unit", u.id, code=u.external_id, name=u.name)
    db.delete(u)
    db.commit()

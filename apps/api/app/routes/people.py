import secrets
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import erp
from app.db import get_db
from app.errors import ApiError, forbidden, not_found
from app.models import ROLES, Course, Enrollment, Offering, OrgUnit, RoleAssignment, Term, User
from app.security import Principal, audit, current_principal, hash_password, load_offering, require

router = APIRouter(tags=["people"])
read_staff = require("admin", "coordinator", "auditor")
admin_only = require("admin")
admin_or_coord = require("admin", "coordinator")


class RoleRef(BaseModel):
    role: str
    offering_id: str | None = None
    cohort_id: str | None = None


class PersonOut(BaseModel):
    id: str
    email: str
    display_name: str
    is_demo: bool
    active: bool
    roles: list[RoleRef]
    enrollments: list[str]
    profile: dict[str, str] = {}


@router.get("/admin/people", response_model=list[PersonOut])
def list_people(q: str = "", programme: str = "", department: str = "", db: Session = Depends(get_db), p: Principal = Depends(read_staff)):
    stmt = select(User).where(User.tenant_id == p.tenant_id).order_by(User.display_name).limit(500)
    if q:
        stmt = stmt.where(User.display_name.ilike(f"%{q[:80]}%") | User.email.ilike(f"%{q[:80]}%")
                          | User.profile["institution_id"].astext.ilike(f"%{q[:80]}%"))
    for key, val in (("programme", programme), ("department", department)):
        if val:
            stmt = stmt.where(User.profile[key].astext == val[:64])
    users = list(db.scalars(stmt))
    ids = [u.id for u in users]
    roles = list(db.scalars(select(RoleAssignment).where(RoleAssignment.user_id.in_(ids))))
    enr = list(db.scalars(select(Enrollment).where(Enrollment.user_id.in_(ids))))
    return [PersonOut(id=str(u.id), email=u.email, display_name=u.display_name, is_demo=u.is_demo, active=u.active,
                      roles=[{"role": r.role, "offering_id": str(r.offering_id) if r.offering_id else None,
                              "cohort_id": str(r.cohort_id) if r.cohort_id else None}
                             for r in roles if r.user_id == u.id],
                      enrollments=[str(e.offering_id) for e in enr if e.user_id == u.id and e.status == "active"],
                      profile={k: v for k, v in (u.profile or {}).items() if k != "must_change_password"}) for u in users]


class ProfileIn(BaseModel):
    institution_id: str = Field(default="", max_length=80)
    programme: str = Field(default="", max_length=120)
    year: str = Field(default="", max_length=20)
    section: str = Field(default="", max_length=40)
    department: str = Field(default="", max_length=120)

    def clean(self, db: Session, tid) -> dict:
        """Programme and department must be on the institution's lists; stored as their codes."""
        out = {k: v.strip() for k, v in self.model_dump().items() if v.strip()}
        org, bad = erp.Units(db, tid).resolve(self.programme, self.department)
        if bad:
            raise ApiError(422, "unknown_unit", bad)
        for k in ("programme", "department"):
            out.pop(k, None)
        return {**out, **org}


class PersonIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=10, max_length=200)
    locale: str = Field(default="en", pattern="^(en|te)$")
    profile: ProfileIn = ProfileIn()


@router.post("/admin/people", response_model=PersonOut, status_code=201)
def create_person(body: PersonIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(admin_only)):
    u = User(tenant_id=p.tenant_id, email=body.email.lower(), display_name=body.display_name,
             password_hash=hash_password(body.password), locale=body.locale, profile=body.profile.clean(db, p.tenant_id))
    db.add(u)
    try:
        db.flush()
    except IntegrityError:
        raise ApiError(409, "email_taken", "A person with this email already exists")
    audit(db, request, p, "people.create", "user", u.id)
    db.commit()
    return PersonOut(id=str(u.id), email=u.email, display_name=u.display_name, is_demo=False, active=True, roles=[],
                     enrollments=[], profile=u.profile)


class PersonEdit(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    active: bool | None = None
    profile: ProfileIn | None = None


@router.put("/admin/people/{user_id}")
def edit_person(user_id: uuid.UUID, body: PersonEdit, request: Request, db: Session = Depends(get_db), p: Principal = Depends(admin_only)):
    u = _scoped_user(db, p, user_id)
    if body.active is False and u.id == p.id:
        raise ApiError(409, "self_deactivate", "You cannot deactivate your own account")
    if body.display_name:
        u.display_name = body.display_name
    if body.active is not None:
        u.active = body.active
    if body.profile is not None:
        keep = {k: v for k, v in (u.profile or {}).items() if k == "must_change_password"}
        u.profile = {**keep, **body.profile.clean(db, p.tenant_id)}
    audit(db, request, p, "people.edit", "user", u.id, fields=[k for k, v in body.model_dump().items() if v is not None])
    db.commit()
    return {"id": str(u.id), "display_name": u.display_name, "active": u.active, "profile": u.profile}


class PasswordsIn(BaseModel):
    user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    offering_id: uuid.UUID | None = None
    only_without_password: bool = True


@router.post("/admin/people/passwords")
def temporary_passwords(body: PasswordsIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(admin_only)):
    """Temporary passwords for imported people (no SSO yet). Returned once, never stored in clear; each person must
    choose a new password at first sign-in. With only_without_password, accounts that already sign in are skipped."""
    ids = set(body.user_ids)
    if body.offering_id:
        ids |= set(db.scalars(select(Enrollment.user_id).where(Enrollment.tenant_id == p.tenant_id, Enrollment.offering_id == body.offering_id,
                                                               Enrollment.status == "active")))
    out = []
    for u in db.scalars(select(User).where(User.tenant_id == p.tenant_id, User.id.in_(ids), User.active.is_(True)).order_by(User.display_name)):
        if u.id == p.id or (body.only_without_password and u.password_hash):
            continue
        pw = "-".join(secrets.token_urlsafe(4).replace("-", "x").replace("_", "y") for _ in range(3))
        u.password_hash = hash_password(pw)
        u.profile = {**(u.profile or {}), "must_change_password": True}
        out.append({"name": u.display_name, "email": u.email, "institution_id": (u.profile or {}).get("institution_id", ""), "password": pw})
    audit(db, request, p, "people.temporary_passwords", "user", "", count=len(out))
    db.commit()
    return {"count": len(out), "people": out}


class RoleIn(BaseModel):
    role: str
    offering_id: uuid.UUID | None = None
    cohort_id: uuid.UUID | None = None


def _scoped_user(db: Session, p: Principal, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if not u or u.tenant_id != p.tenant_id:
        raise not_found("person")
    return u


@router.post("/admin/people/{user_id}/roles", status_code=201)
def assign_role(user_id: uuid.UUID, body: RoleIn, request: Request, db: Session = Depends(get_db),
                p: Principal = Depends(admin_only)):
    if body.role not in ROLES:
        raise ApiError(422, "invalid_role", f"Role must be one of {', '.join(ROLES)}")
    u = _scoped_user(db, p, user_id)
    for model, val in ((Offering, body.offering_id), (OrgUnit, body.cohort_id)):
        if val and (not (row := db.get(model, val)) or row.tenant_id != p.tenant_id):
            raise not_found("scope")
    ra = RoleAssignment(tenant_id=p.tenant_id, user_id=u.id, role=body.role, offering_id=body.offering_id,
                        cohort_id=body.cohort_id)
    db.add(ra)
    try:
        db.flush()
    except IntegrityError:
        raise ApiError(409, "duplicate_role", "This role is already assigned")
    audit(db, request, p, "people.role_assign", "user", u.id, role=body.role,
          offering_id=str(body.offering_id or ""), cohort_id=str(body.cohort_id or ""))
    db.commit()
    return {"id": str(ra.id)}


@router.post("/admin/people/{user_id}/roles/remove")
def remove_role(user_id: uuid.UUID, body: RoleIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(admin_only)):
    u = _scoped_user(db, p, user_id)
    ra = db.scalar(select(RoleAssignment).where(RoleAssignment.user_id == u.id, RoleAssignment.role == body.role,
                                                RoleAssignment.offering_id == body.offering_id if body.offering_id else RoleAssignment.offering_id.is_(None),
                                                RoleAssignment.cohort_id == body.cohort_id if body.cohort_id else RoleAssignment.cohort_id.is_(None)))
    if not ra:
        raise not_found("role")
    if u.id == p.id and body.role == "admin":
        raise ApiError(409, "self_demote", "You cannot remove your own admin role")
    db.delete(ra)
    audit(db, request, p, "people.role_remove", "user", u.id, role=body.role, offering_id=str(body.offering_id or ""))
    db.commit()
    return {"removed": True}


class EnrollIn(BaseModel):
    user_id: uuid.UUID
    offering_id: uuid.UUID


@router.post("/admin/enrollments", status_code=201)
def enroll(body: EnrollIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(admin_or_coord)):
    u = _scoped_user(db, p, body.user_id)
    off = db.get(Offering, body.offering_id)
    if not off or off.tenant_id != p.tenant_id:
        raise not_found("offering")
    existing = db.scalar(select(Enrollment).where(Enrollment.user_id == u.id, Enrollment.offering_id == off.id))
    if existing:
        if existing.status != "active":
            existing.status = "active"
            audit(db, request, p, "enrollment.reactivate", "enrollment", existing.id)
            db.commit()
        return {"id": str(existing.id), "version_id": str(existing.version_id) if existing.version_id else None}
    e = Enrollment(tenant_id=p.tenant_id, user_id=u.id, offering_id=off.id, version_id=off.current_version_id)
    db.add(e)
    audit(db, request, p, "enrollment.create", "enrollment", "", user_id=str(u.id), offering_id=str(off.id))
    db.commit()
    return {"id": str(e.id), "version_id": str(e.version_id) if e.version_id else None}


@router.get("/users/{user_id}")
def get_user(user_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    u = _scoped_user(db, p, user_id)
    if u.id != p.id and not p.tenant_role("admin", "coordinator", "auditor"):
        # faculty may view learners enrolled in offerings they teach
        offs = db.scalars(select(Offering).join(Enrollment, Enrollment.offering_id == Offering.id)
                          .where(Enrollment.user_id == u.id))
        if not any(p.staff_for_offering(o, "faculty") for o in offs):
            raise not_found("person")
    return {"id": str(u.id), "display_name": u.display_name, "email": u.email, "is_demo": u.is_demo}


@router.get("/offerings/{offering_id}/roster")
def roster(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, _ = load_offering(db, p, offering_id)
    if not p.staff_for_offering(off):
        raise forbidden()
    rows = db.execute(select(User, Enrollment).join(Enrollment, Enrollment.user_id == User.id)
                      .where(Enrollment.offering_id == off.id).order_by(User.display_name)).all()
    return [{"id": str(u.id), "display_name": u.display_name, "status": e.status, "is_demo": u.is_demo, "email": u.email,
             "institution_id": (u.profile or {}).get("institution_id", ""), "section": (u.profile or {}).get("section", "")}
            for u, e in rows]


# ---------------------------------------------------------------- organisation structure
class OrgUnitIn(BaseModel):
    kind: str = Field(pattern="^(campus|department|programme|cohort)$")
    external_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    parent_id: uuid.UUID | None = None


class TermIn(BaseModel):
    external_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    starts_on: date | None = None
    ends_on: date | None = None


class OfferingIn(BaseModel):
    external_id: str = Field(min_length=1, max_length=64)
    course_id: uuid.UUID
    term_id: uuid.UUID | None = None
    cohort_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)


@router.get("/admin/org")
def org(db: Session = Depends(get_db), p: Principal = Depends(read_staff)):
    t = p.tenant_id
    return {
        "units": [{"id": str(u.id), "kind": u.kind, "external_id": u.external_id, "name": u.name,
                   "parent_id": str(u.parent_id) if u.parent_id else None}
                  for u in db.scalars(select(OrgUnit).where(OrgUnit.tenant_id == t).order_by(OrgUnit.kind))],
        "terms": [{"id": str(x.id), "external_id": x.external_id, "name": x.name}
                  for x in db.scalars(select(Term).where(Term.tenant_id == t))],
        "offerings": [{"id": str(o.id), "external_id": o.external_id, "title": o.title, "course_id": str(o.course_id),
                       "cohort_id": str(o.cohort_id) if o.cohort_id else None,
                       "current_version_id": str(o.current_version_id) if o.current_version_id else None}
                      for o in db.scalars(select(Offering).where(Offering.tenant_id == t))],
        "courses": [{"id": str(c.id), "code": c.code, "title": c.title}
                    for c in db.scalars(select(Course).where(Course.tenant_id == t))],
    }


def _create(db, request, p, row, action):
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        raise ApiError(409, "duplicate", "An item with this ID already exists")
    audit(db, request, p, action, row.__tablename__, row.id)
    db.commit()
    return {"id": str(row.id)}


@router.post("/admin/org-units", status_code=201)
def create_unit(body: OrgUnitIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(admin_only)):
    if body.parent_id and ((par := db.get(OrgUnit, body.parent_id)) is None or par.tenant_id != p.tenant_id):
        raise not_found("parent")
    return _create(db, request, p, OrgUnit(tenant_id=p.tenant_id, **body.model_dump()), "org.unit_create")


@router.post("/admin/terms", status_code=201)
def create_term(body: TermIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(admin_only)):
    return _create(db, request, p, Term(tenant_id=p.tenant_id, **body.model_dump()), "org.term_create")


@router.post("/admin/offerings", status_code=201)
def create_offering(body: OfferingIn, request: Request, db: Session = Depends(get_db),
                    p: Principal = Depends(admin_or_coord)):
    for model, val in ((Course, body.course_id), (Term, body.term_id), (OrgUnit, body.cohort_id)):
        if val and ((row := db.get(model, val)) is None or row.tenant_id != p.tenant_id):
            raise not_found("linked record")
    return _create(db, request, p, Offering(tenant_id=p.tenant_id, **body.model_dump()), "org.offering_create")

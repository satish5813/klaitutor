from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.errors import ApiError
from app.models import Course, CourseVersion, Enrollment, Offering, Tenant, User
from app.security import (
    Principal,
    audit,
    create_session,
    current_principal,
    end_session,
    throttle_check,
    throttle_fail,
    throttle_reset,
    hash_password,
    verify_password,
)

router = APIRouter(tags=["auth"])


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class RoleOut(BaseModel):
    role: str
    offering_id: str | None = None
    cohort_id: str | None = None


class MeOut(BaseModel):
    id: str
    email: str
    display_name: str
    locale: str
    is_demo: bool
    tenant: str
    roles: list[RoleOut]
    csrf_token: str | None = None
    must_change_password: bool = False


def _me(db: Session, p: Principal, csrf: str | None = None) -> MeOut:
    t = db.get(Tenant, p.tenant_id)
    return MeOut(id=str(p.id), email=p.user.email, display_name=p.user.display_name, locale=p.user.locale,
                 is_demo=p.user.is_demo, tenant=t.name, csrf_token=csrf,
                 must_change_password=bool((p.user.profile or {}).get("must_change_password")),
                 roles=[RoleOut(role=r.role, offering_id=str(r.offering_id) if r.offering_id else None,
                                cohort_id=str(r.cohort_id) if r.cohort_id else None) for r in p.roles])


@router.post("/auth/login", response_model=MeOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    key = f"{request.client.host if request.client else '-'}|{body.email.lower()}"
    throttle_check(key)
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not user.active or not verify_password(user.password_hash, body.password):
        throttle_fail(key)
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect")
    throttle_reset(key)
    return _start(db, request, response, user, "auth.login")


def _start(db: Session, request: Request, response: Response, user: User, action: str) -> MeOut:
    token, csrf = create_session(db, user)
    from app.models import RoleAssignment

    p = Principal(user, list(db.scalars(select(RoleAssignment).where(RoleAssignment.user_id == user.id))))
    audit(db, request, p, action, "user", user.id)
    db.commit()
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie("sid", token, httponly=True, samesite="lax", secure=settings.cookie_secure,
                        max_age=max_age, path="/")
    response.set_cookie("csrf", csrf, httponly=False, samesite="lax", secure=settings.cookie_secure,
                        max_age=max_age, path="/")
    return _me(db, p, csrf)


# One-click demo sign-in. Off unless DEMO_QUICK_LOGIN=true, and never in production. It signs in only these fixed demo accounts, with no password
# handled anywhere, and every use is audited. Remove with the demo: set the flag off (or delete the setting) and the endpoints answer 404.
DEMO_ACCOUNTS = {"admin": ("Admin", "admin@demo.example.org"), "coordinator": ("Course coordinator", "coordinator@demo.example.org"),
                 "learner": ("Learner", "learner1@demo.example.org")}


def demo_on() -> bool:
    return settings.demo_quick_login and settings.env != "prod"


@router.get("/auth/demo")
def demo_accounts():
    return {"enabled": demo_on(), "accounts": [{"key": k, "label": v[0]} for k, v in DEMO_ACCOUNTS.items()] if demo_on() else []}


class DemoIn(BaseModel):
    role: str


@router.post("/auth/demo-login", response_model=MeOut)
def demo_login(body: DemoIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not demo_on() or body.role not in DEMO_ACCOUNTS:
        raise ApiError(404, "not_found", "Not found")
    user = db.scalar(select(User).where(User.email == DEMO_ACCOUNTS[body.role][1]))
    if not user or not user.active:
        raise ApiError(404, "not_found", "Not found")
    return _start(db, request, response, user, "auth.demo_login")


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db),
           p: Principal = Depends(current_principal)):
    end_session(db, request.cookies.get("sid"))
    audit(db, request, p, "auth.logout", "user", p.id)
    db.commit()
    response.delete_cookie("sid", path="/")
    response.delete_cookie("csrf", path="/")


@router.get("/auth/sso")
def sso():
    if not settings.sso_enabled or not settings.sso_issuer:
        raise ApiError(503, "sso_disabled", "Single sign-on is not configured for this installation")
    raise ApiError(501, "sso_not_implemented", "SSO adapter is configured but the institution contract is pending")


@router.get("/me", response_model=MeOut)
def me(request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    return _me(db, p, None)


class PrefsIn(BaseModel):
    locale: str | None = Field(default=None, pattern="^(en|te)$")
    reduced_motion: bool | None = None
    speech_rate: float | None = Field(default=None, ge=0.5, le=2)


@router.patch("/me/preferences", response_model=MeOut)
def update_prefs(body: PrefsIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    if body.locale:
        p.user.locale = body.locale
    prefs = dict(p.user.preferences or {})
    prefs.update({k: v for k, v in body.model_dump().items() if v is not None and k != "locale"})
    p.user.preferences = prefs
    db.add(p.user)
    db.commit()
    return _me(db, p)


class PasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


@router.post("/me/password", response_model=MeOut)
def change_password(body: PasswordIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    key = f"pw|{p.id}"
    throttle_check(key)
    if not verify_password(p.user.password_hash, body.current_password):
        throttle_fail(key)
        raise ApiError(403, "wrong_password", "The current password is not correct")
    if body.new_password == body.current_password:
        raise ApiError(422, "same_password", "Choose a password different from the temporary one")
    throttle_reset(key)
    p.user.password_hash = hash_password(body.new_password)
    p.user.profile = {k: v for k, v in (p.user.profile or {}).items() if k != "must_change_password"}
    audit(db, request, p, "auth.password_change", "user", p.id)
    db.commit()
    return _me(db, p)


class EnrollmentOut(BaseModel):
    offering_id: str
    offering_title: str
    course_code: str
    course_title: str
    version_id: str | None
    version_label: str | None
    is_demo: bool


@router.get("/enrollments", response_model=list[EnrollmentOut])
@router.get("/me/enrollments", response_model=list[EnrollmentOut])
def my_enrollments(db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    rows = db.execute(
        select(Enrollment, Offering, Course, CourseVersion)
        .join(Offering, Offering.id == Enrollment.offering_id)
        .join(Course, Course.id == Offering.course_id)
        .outerjoin(CourseVersion, CourseVersion.id == Enrollment.version_id)
        .where(Enrollment.user_id == p.id, Enrollment.status == "active", Offering.tenant_id == p.tenant_id)
    ).all()
    return [EnrollmentOut(offering_id=str(o.id), offering_title=o.title, course_code=c.code, course_title=c.title,
                          version_id=str(v.id) if v else None, version_label=v.label if v else None,
                          is_demo=bool(v and v.is_demo)) for _, o, c, v in rows]

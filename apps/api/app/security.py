import hashlib
import secrets
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.errors import ApiError, forbidden
from app.models import AuditLog, AuthSession, Enrollment, Offering, RoleAssignment, User

_ph = PasswordHasher()
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(hashed: str | None, pw: str) -> bool:
    if not hashed:
        return False
    try:
        return _ph.verify(hashed, pw)
    except VerificationError:
        return False


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ponytail: in-process throttle; move to Redis when running several API processes.
_failures: dict[str, list[float]] = defaultdict(list)


def throttle_check(key: str) -> None:
    now = time.monotonic()
    _failures[key] = [t for t in _failures[key] if now - t < 900]
    if len(_failures[key]) >= settings.login_max_failures:
        raise ApiError(429, "too_many_attempts", "Too many failed sign-in attempts. Try again in 15 minutes.")


def throttle_fail(key: str) -> None:
    _failures[key].append(time.monotonic())


def throttle_reset(key: str) -> None:
    _failures.pop(key, None)


def create_session(db: Session, user: User) -> tuple[str, str]:
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    db.add(AuthSession(token_hash=_sha(token), user_id=user.id, csrf_token=csrf,
                       expires_at=datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)))
    return token, csrf


def end_session(db: Session, token: str | None) -> None:
    if token:
        db.query(AuthSession).filter_by(token_hash=_sha(token)).delete()


class Principal:
    """The signed-in user plus their role assignments, loaded once per request."""

    def __init__(self, user: User, roles: list[RoleAssignment]):
        self.user, self.roles = user, roles
        self.id, self.tenant_id = user.id, user.tenant_id

    def tenant_role(self, *roles: str) -> bool:
        return any(r.role in roles and r.offering_id is None and r.cohort_id is None for r in self.roles)

    def any_role(self, *roles: str) -> bool:
        return any(r.role in roles for r in self.roles)

    def staff_for_offering(self, offering: Offering, *roles: str) -> bool:
        roles = roles or ("admin", "coordinator", "faculty", "auditor")
        for r in self.roles:
            if r.role not in roles:
                continue
            if r.offering_id is None and r.cohort_id is None:
                return True
            if r.offering_id == offering.id or (r.cohort_id and r.cohort_id == offering.cohort_id):
                return True
        return False


PASSWORD_CHANGE_PATHS = {"/api/v1/me", "/api/v1/me/password", "/api/v1/auth/logout"}  # all a temporary password can reach


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    token = request.cookies.get("sid")
    if not token:
        raise ApiError(401, "not_signed_in", "Please sign in")
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == _sha(token)))
    if not sess or sess.expires_at < datetime.now(UTC):
        raise ApiError(401, "session_expired", "Your session has ended. Please sign in again")
    if request.method not in SAFE_METHODS and not secrets.compare_digest(
        request.headers.get("x-csrf-token", ""), sess.csrf_token
    ):
        raise ApiError(403, "csrf_failed", "Security check failed. Reload the page and try again")
    user = db.get(User, sess.user_id)
    if not user or not user.active:
        raise ApiError(401, "not_signed_in", "Please sign in")
    if (user.profile or {}).get("must_change_password") and request.url.path.rstrip("/") not in PASSWORD_CHANGE_PATHS:
        raise ApiError(403, "password_change_required", "Choose a new password before continuing")
    roles = list(db.scalars(select(RoleAssignment).where(RoleAssignment.user_id == user.id)))
    request.state.user_id = user.id
    return Principal(user, roles)


def require(*roles: str):
    """Dependency: tenant-scoped role required (admin, coordinator, auditor ...)."""

    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if not p.tenant_role(*roles):
            raise forbidden()
        return p

    return dep


def require_staff(p: Principal = Depends(current_principal)) -> Principal:
    if not p.any_role("admin", "coordinator", "faculty", "auditor"):
        raise forbidden()
    return p


def load_offering(db: Session, p: Principal, offering_id: uuid.UUID, *, staff_roles: tuple = ()) -> tuple[
        Offering, Enrollment | None]:
    """Offering visible to an enrolled learner or scoped staff, else 404."""
    from app.errors import not_found

    off = db.get(Offering, offering_id)
    if not off or off.tenant_id != p.tenant_id:
        raise not_found("offering")
    enr = db.scalar(select(Enrollment).where(Enrollment.user_id == p.id, Enrollment.offering_id == off.id,
                                             Enrollment.status == "active"))
    if enr is None and not p.staff_for_offering(off, *staff_roles):
        raise not_found("offering")
    return off, enr


def audit(db: Session, request: Request | None, p: Principal | None, action: str, target_type: str = "",
          target_id: str = "", **detail) -> None:
    db.add(AuditLog(tenant_id=p.tenant_id if p else None, actor_id=p.id if p else None, action=action,
                    target_type=target_type, target_id=str(target_id), detail=detail,
                    request_id=getattr(request.state, "request_id", None) if request else None))


def new_id() -> uuid.UUID:
    return uuid.uuid4()

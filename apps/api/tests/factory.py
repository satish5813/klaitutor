"""Small builders for test worlds. Demo data only."""
from app.models import Course, CourseVersion, Enrollment, Offering, OrgUnit, RoleAssignment, Tenant, User
from app.security import hash_password

PW = "demo-pass-123"
_HASH = None


def _pw():
    global _HASH
    _HASH = _HASH or hash_password(PW)
    return _HASH


def tenant(db, ext="uni-a"):
    t = Tenant(external_id=ext, name=f"Demo University {ext}")
    db.add(t)
    db.flush()
    return t


def user(db, t, email, role=None, offering=None, cohort=None, name=None):
    u = User(tenant_id=t.id, email=email, display_name=name or email.split("@")[0], password_hash=_pw(), is_demo=True)
    db.add(u)
    db.flush()
    if role:
        db.add(RoleAssignment(tenant_id=t.id, user_id=u.id, role=role, offering_id=offering.id if offering else None,
                              cohort_id=cohort.id if cohort else None))
    db.flush()
    return u


def offering(db, t, code="C1", cohort=None, version=True):
    c = Course(tenant_id=t.id, code=code, title=f"Course {code}", weeks=12, settings={"readiness": {"required": False}})  # on in test_47 only
    db.add(c)
    db.flush()
    v = None
    if version:
        v = CourseVersion(tenant_id=t.id, course_id=c.id, number=1, status="published", label="v1", is_demo=True)
        db.add(v)
        db.flush()
    o = Offering(tenant_id=t.id, external_id=f"OFF-{code}", course_id=c.id, title=f"{code} offering",
                 cohort_id=cohort.id if cohort else None, current_version_id=v.id if v else None)
    db.add(o)
    db.flush()
    return o


def cohort(db, t, ext="CH1"):
    u = OrgUnit(tenant_id=t.id, kind="cohort", external_id=ext, name=f"Cohort {ext}")
    db.add(u)
    db.flush()
    return u


def enroll(db, u, o):
    e = Enrollment(tenant_id=u.tenant_id, user_id=u.id, offering_id=o.id, version_id=o.current_version_id)
    db.add(e)
    db.flush()
    return e

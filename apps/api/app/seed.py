"""Idempotent local demo seed. Demo data only: generated credentials, no real learners.

Usage: uv run python -m app.seed
Credentials are written to var/dev-credentials.json (git-ignored), never printed.
"""
import json
import secrets
from pathlib import Path

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Course, Enrollment, Offering, OrgUnit, RoleAssignment, Tenant, Term, User
from app.security import hash_password

SPEC = Path(__file__).resolve().parents[3] / "tutor-spec" / "course.json"
CREDS = Path("var/dev-credentials.json")

PEOPLE = [
    ("admin@demo.example.org", "Demo Admin", "admin"),
    ("coordinator@demo.example.org", "Demo Coordinator", "coordinator"),
    ("faculty@demo.example.org", "Demo Faculty", "faculty"),
    ("auditor@demo.example.org", "Demo Auditor", "auditor"),
    ("learner1@demo.example.org", "Asha (demo learner)", "learner"),
    ("learner2@demo.example.org", "Ravi (demo learner)", "learner"),
]


def get_or_create(db, model, defaults=None, **key):
    row = db.scalar(select(model).filter_by(**key))
    if row is None:
        row = model(**key, **(defaults or {}))
        db.add(row)
        db.flush()
    return row


def seed_world(db) -> dict:
    t = get_or_create(db, Tenant, external_id="demo-university", defaults={"name": "Demo University (local demo)"})
    campus = get_or_create(db, OrgUnit, tenant_id=t.id, kind="campus", external_id="MAIN", defaults={"name": "Main campus"})
    dept = get_or_create(db, OrgUnit, tenant_id=t.id, kind="department", external_id="MGMT",
                         defaults={"name": "Management", "parent_id": campus.id})
    prog = get_or_create(db, OrgUnit, tenant_id=t.id, kind="programme", external_id="BBA-2026",
                         defaults={"name": "BBA 2026 (demo)", "parent_id": dept.id})
    cohort = get_or_create(db, OrgUnit, tenant_id=t.id, kind="cohort", external_id="BBA-2026-A",
                           defaults={"name": "Section A (demo)", "parent_id": prog.id})
    term = get_or_create(db, Term, tenant_id=t.id, external_id="2026-ODD", defaults={"name": "2026 odd semester"})
    spec = json.loads(SPEC.read_text())
    course = get_or_create(db, Course, tenant_id=t.id, code=f"DEMO-{spec['code']}",  # the real code stays free for a real course
                           defaults={"title": spec["title"], "weeks": 12, "discipline": "management",
                                     "programme_id": prog.id, "settings": {"source_note": spec["status"]}})
    off = get_or_create(db, Offering, tenant_id=t.id, external_id=f"{spec['code']}-2026-A",
                        defaults={"course_id": course.id, "term_id": term.id, "cohort_id": cohort.id,
                                  "title": f"{spec['title']} · Section A"})
    creds = json.loads(CREDS.read_text()) if CREDS.exists() else {}
    users = {}
    for email, name, role in PEOPLE:
        u = db.scalar(select(User).where(User.email == email))
        if u is None or email not in creds:
            creds[email] = secrets.token_urlsafe(12)
        if u is None:
            u = User(tenant_id=t.id, email=email, display_name=name, is_demo=True)
            db.add(u)
        u.password_hash = hash_password(creds[email])
        db.flush()
        scope = {"cohort_id": cohort.id} if role == "faculty" else {}
        get_or_create(db, RoleAssignment, tenant_id=t.id, user_id=u.id, role=role, offering_id=None,
                      cohort_id=scope.get("cohort_id"))
        if role == "learner":
            get_or_create(db, Enrollment, tenant_id=t.id, user_id=u.id, offering_id=off.id,
                          defaults={"version_id": off.current_version_id})
        users[role if role != "learner" else email.split("@")[0]] = u
    CREDS.parent.mkdir(parents=True, exist_ok=True)
    CREDS.write_text(json.dumps(creds, indent=2))
    CREDS.chmod(0o600)
    return {"tenant": t, "course": course, "offering": off, "cohort": cohort, "users": users, "spec": spec}


def main():
    db = SessionLocal()
    try:
        w = seed_world(db)
        from app import seed_hooks

        for hook in seed_hooks.HOOKS:
            hook(db, w)
        db.commit()
        print(f"Seeded demo tenant. Credentials for {len(PEOPLE)} demo accounts are in {CREDS} (git-ignored).")
    finally:
        db.close()


if __name__ == "__main__":
    main()

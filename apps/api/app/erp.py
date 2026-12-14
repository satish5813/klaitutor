"""Read-only ERP adapter (contract erp-v1, docs/erp-adapter.md). It maps ERP person ids to local users and applies
people, enrolments and teaching assignments after a preview. It never writes to the ERP and never deletes locally:
records missing from the feed are reported for a person to decide.

Sources: fixture (a labelled demo feed; everything it creates is marked demo), http (GET {ERP_BASE_URL}/feed with a
bearer token) or a feed an admin uploads. The feed hash (feed + last applied sync) is the idempotency key, and the
external-id mapping's unique keys make any later sync update rather than duplicate.

Staff spreadsheets (app.sheets) and the in-app forms produce the same feed with source 'spreadsheet'."""
import hashlib
import json
import re
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Course, Enrollment, ErpSync, ExternalRef, Offering, OrgUnit, RoleAssignment, Term, User

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Person(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(max_length=254)
    kind: str = Field(default="learner", pattern="^(learner|faculty)$")
    programme: str = Field(default="", max_length=120)
    year: str = Field(default="", max_length=20)
    section: str = Field(default="", max_length=40)
    department: str = Field(default="", max_length=120)

    def profile(self) -> dict:
        return {"institution_id": self.id, **{k: v for k in PROFILE if (v := getattr(self, k).strip())}}


PROFILE = ("programme", "year", "section", "department")


class Unit(BaseModel):
    """A department, or a programme inside a department. People's programme/department must name one of these."""
    model_config = ConfigDict(extra="ignore")
    kind: str = Field(pattern="^(department|programme)$")
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    department: str = Field(default="", max_length=200)  # programmes: the department's code or name


class Units:
    """Departments and programmes by code or name (case-insensitive), including ones a feed is about to create."""
    def __init__(self, db: Session, tid):
        rows = list(db.scalars(select(OrgUnit).where(OrgUnit.tenant_id == tid, OrgUnit.kind.in_(("department", "programme")))))
        by_id = {u.id: u for u in rows}
        self.rows = {(u.kind, u.external_id.upper()): u for u in rows}  # existing units; new codes map to None
        self.codes = {k: u.external_id for k, u in self.rows.items()}
        self.parent = {k: by_id[u.parent_id].external_id for k, u in self.rows.items() if k[0] == "programme" and u.parent_id in by_id}
        self.names = {(u.kind, u.name.strip().lower()): u.external_id for u in rows}

    def add(self, unit: Unit, parent: str = ""):
        k = (unit.kind, unit.code.strip().upper())
        self.rows.setdefault(k, None)
        self.codes.setdefault(k, unit.code.strip())
        self.names[(unit.kind, unit.name.strip().lower())] = self.codes[k]
        if parent:
            self.parent[k] = parent

    def code(self, kind: str, value: str) -> str | None:
        return self.codes.get((kind, value.strip().upper())) or self.names.get((kind, value.strip().lower()))

    def resolve(self, programme: str, department: str) -> tuple[dict, str | None]:
        """({programme, department} as codes, error). A programme fills in its department."""
        out = {}
        if programme.strip():
            if not (c := self.code("programme", programme)):
                return {}, f"Programme '{programme.strip()}' is not in the list; add it under Departments & programmes first"
            out["programme"] = c
            if dep := self.parent.get(("programme", c.upper())):
                out["department"] = dep
        if department.strip():
            if not (c := self.code("department", department)):
                return {}, f"Department '{department.strip()}' is not in the list; add it under Departments & programmes first"
            if out.get("department") and out["department"] != c:
                return {}, f"Programme {out['programme']} belongs to department {out['department']}, not {c}"
            out["department"] = c
        return out, None


class ClassRow(BaseModel):
    """A class (offering): one course, one term, one section."""
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1, max_length=64)
    course: str = Field(min_length=1, max_length=40)
    term: str = Field(min_length=1, max_length=64)
    section: str = Field(default="", max_length=40)
    title: str = Field(default="", max_length=300)


class Link(BaseModel):
    model_config = ConfigDict(extra="ignore")
    person: str = Field(max_length=80)
    offering: str = Field(max_length=64)


class Feed(BaseModel):
    model_config = ConfigDict(extra="ignore")
    units: list[Unit] = Field(default_factory=list, max_length=2000)
    people: list[Person] = Field(default_factory=list, max_length=20000)
    offerings: list[ClassRow] = Field(default_factory=list, max_length=5000)
    enrolments: list[Link] = Field(default_factory=list, max_length=100000)
    teaching: list[Link] = Field(default_factory=list, max_length=20000)


class SourceError(Exception):
    pass


def status() -> dict:
    p = (settings.erp_provider or "").strip().lower()
    if p == "fixture":
        return {"provider": "fixture", "available": True, "label": "Demo feed (not a real ERP). Everything it creates is marked as demo data."}
    if p == "http" and settings.erp_base_url:
        return {"provider": "http", "available": True, "label": f"ERP feed at {settings.erp_base_url} (read-only; checked when you preview)"}
    return {"provider": "none", "available": False, "label": "No ERP is connected. You can still upload an exported feed to preview."}


def fetch() -> tuple[Feed, str]:
    st = status()
    if st["provider"] == "fixture":
        from app.content.demo_erp import FEED
        return Feed.model_validate(FEED), "fixture"
    if st["provider"] == "http":
        tok = settings.erp_token.get_secret_value() if settings.erp_token else ""
        try:
            r = httpx.get(f"{settings.erp_base_url.rstrip('/')}/feed", headers={"authorization": f"Bearer {tok}"}, timeout=15)
            r.raise_for_status()
            return Feed.model_validate(r.json()), "http"
        except (httpx.HTTPError, ValueError) as e:
            raise SourceError(f"The ERP feed could not be read ({type(e).__name__})") from e
    raise SourceError("No ERP is connected")


def _last_sync(db: Session, tid) -> str:
    return str(db.scalar(select(ErpSync.id).where(ErpSync.tenant_id == tid).order_by(ErpSync.created_at.desc()).limit(1)) or "")


def feed_hash(feed: Feed, source: str, after: str = "") -> str:
    """Idempotency key: this feed, previewed after the institution's last applied sync. A retried or double-clicked
    apply replays; the same sheet uploaded again later (after other changes) is a new apply."""
    return hashlib.sha256((source + after + json.dumps(feed.model_dump(), sort_keys=True)).encode()).hexdigest()


def preview(db: Session, tid, feed: Feed, source: str) -> dict:
    changes: list[dict] = []
    conflicts: list[dict] = []
    plan: dict = {}  # erp person id -> (action, user or None, Person)

    def conflict(kind, ref, reason):
        conflicts.append({"kind": kind, "ref": ref, "reason": reason})

    units = Units(db, tid)
    new_units: dict = {}  # (kind, CODE) -> (Unit, parent department code)
    for un in sorted(feed.units, key=lambda x: x.kind != "department"):  # departments first: programmes name them
        key = (un.kind, un.code.strip().upper())
        if key in new_units:
            conflict(un.kind, un.code, f"The same {un.kind} code appears more than once")
            continue
        parent = ""
        if un.kind == "programme":
            if not un.department.strip():
                conflict(un.kind, un.code, "A programme needs its department")
                continue
            if not (parent := units.code("department", un.department) or ""):
                conflict(un.kind, un.code, f"Department '{un.department.strip()}' is not in the list or this sheet")
                continue
        old = units.rows.get(key)
        if old is None:
            other = units.names.get((un.kind, un.name.strip().lower()))
            if other and other.upper() != key[1]:
                conflict(un.kind, un.code, f"The name '{un.name.strip()}' is already used by {un.kind} {other}")
                continue
            changes.append({"kind": un.kind, "ref": un.code.strip(), "action": "create", "detail": un.name.strip() + (f" in {parent}" if parent else "")})
        else:
            diff = [x for x, new, cur in (("name", un.name.strip(), old.name), ("department", parent, units.parent.get(key, ""))) if new and new != cur]
            changes.append({"kind": un.kind, "ref": old.external_id, "action": "update" if diff else "unchanged",
                            "detail": ", ".join(diff) or old.name})
        new_units[key] = (un, parent)
        units.add(un, parent)

    refs = {r.external_id: r for r in db.scalars(select(ExternalRef).where(ExternalRef.tenant_id == tid, ExternalRef.system == "erp",
                                                                            ExternalRef.kind == "person"))}
    linked = {r.local_id: r.external_id for r in refs.values()}
    seen_email: dict = {}
    profiles: dict = {}  # erp person id -> profile with programme/department as list codes
    for p in feed.people:
        email = p.email.strip().lower()
        if p.id in plan:
            conflict("person", p.id, "The same ERP id appears more than once in the feed")
            continue
        if not EMAIL.match(email):
            conflict("person", p.id, "Email address is missing or invalid")
            plan[p.id] = ("conflict", None, p)
            continue
        if email in seen_email:
            conflict("person", p.id, f"Email is also used by ERP id {seen_email[email]} in this feed")
            plan[p.id] = ("conflict", None, p)
            continue
        seen_email[email] = p.id
        org, bad = units.resolve(p.programme, p.department)
        if bad:
            conflict("person", p.id, bad)
            plan[p.id] = ("conflict", None, p)
            continue
        prof = {**p.profile(), **org}
        profiles[p.id] = prof
        by_email = db.scalar(select(User).where(func.lower(User.email) == email))
        ref = refs.get(p.id)
        if ref:
            u = db.get(User, ref.local_id)
            if by_email and by_email.id != u.id:
                conflict("person", p.id, "The new email already belongs to another account")
                plan[p.id] = ("conflict", u, p)
                continue
            diff = [f for f, new, old in (("name", p.name, u.display_name), ("email", email, u.email.lower())) if new != old]
            diff += [k for k in PROFILE if prof.get(k) and prof[k] != (u.profile or {}).get(k)]
            plan[p.id] = ("update" if diff else "unchanged", u, p)
            changes.append({"kind": "person", "ref": p.id, "action": plan[p.id][0], "detail": ", ".join(diff) or p.name})
        elif by_email:
            if by_email.tenant_id != tid:
                conflict("person", p.id, "This email is already registered and cannot be linked here")
                plan[p.id] = ("conflict", None, p)
            elif by_email.id in linked:
                conflict("person", p.id, f"This account is already linked to ERP id {linked[by_email.id]}")
                plan[p.id] = ("conflict", by_email, p)
            else:
                plan[p.id] = ("link", by_email, p)
                changes.append({"kind": "person", "ref": p.id, "action": "link", "detail": f"existing account {by_email.display_name}"
                                + (f"; name becomes {p.name}" if p.name != by_email.display_name else "")})
        else:
            plan[p.id] = ("create", None, p)
            changes.append({"kind": "person", "ref": p.id, "action": "create", "detail": p.name})

    offerings = {o.external_id: o for o in db.scalars(select(Offering).where(Offering.tenant_id == tid))}
    courses = {c.code.upper(): c for c in db.scalars(select(Course).where(Course.tenant_id == tid))}
    terms = {t.external_id: t for t in db.scalars(select(Term).where(Term.tenant_id == tid))}
    new_classes: dict = {}  # id -> (course, ClassRow) created by this feed
    new_terms = set()
    for c in feed.offerings:
        course = courses.get(c.course.strip().upper())
        if c.id in offerings:
            o = offerings[c.id]
            act = "update" if c.title.strip() and c.title.strip() != o.title else "unchanged"
            changes.append({"kind": "class", "ref": c.id, "action": act, "detail": c.title.strip() or o.title})
        elif c.id in new_classes:
            conflict("class", c.id, "The same class appears more than once in the feed")
        elif not course:
            conflict("class", c.id, f"Course {c.course} does not exist here; create the course first")
        else:
            new_classes[c.id] = (course, c)
            if c.term not in terms and c.term not in new_terms:
                new_terms.add(c.term)
                changes.append({"kind": "term", "ref": c.term, "action": "create", "detail": f"term {c.term}"})
            changes.append({"kind": "class", "ref": c.id, "action": "create", "detail": c.title.strip() or _class_title(course, c)})

    def person_user(pid):
        if pid in plan:
            a, u, _ = plan[pid]
            return a, u
        if pid in refs:
            return "unchanged", db.get(User, refs[pid].local_id)
        return None, None

    for kind, rows in (("enrolment", feed.enrolments), ("teaching", feed.teaching)):
        dup = set()
        for link in rows:
            ref = f"{link.person} → {link.offering}"
            if (link.person, link.offering) in dup:
                continue
            dup.add((link.person, link.offering))
            a, u = person_user(link.person)
            off = offerings.get(link.offering) or (new_classes.get(link.offering) and _Pending(link.offering, new_classes[link.offering]))
            if a is None:
                conflict(kind, ref, "Person is not in the feed and has not been synced before")
            elif a == "conflict":
                conflict(kind, ref, "Person has an unresolved conflict")
            elif not off:
                conflict(kind, ref, "Offering id is not known here; create the offering first")
            elif kind == "teaching" and link.person in plan and plan[link.person][2].kind != "faculty":
                conflict(kind, ref, "Only faculty records can be assigned to teach")
            elif u is None or isinstance(off, _Pending):
                changes.append({"kind": kind, "ref": ref, "action": "create", "detail": off.title})
            elif kind == "enrolment":
                e = db.scalar(select(Enrollment).where(Enrollment.user_id == u.id, Enrollment.offering_id == off.id))
                act = "create" if not e else "unchanged" if e.status == "active" else "update"
                changes.append({"kind": kind, "ref": ref, "action": act, "detail": off.title + (" (reactivate)" if act == "update" else "")})
            else:
                ra = db.scalar(select(RoleAssignment).where(RoleAssignment.user_id == u.id, RoleAssignment.role == "faculty",
                                                            RoleAssignment.offering_id == off.id))
                changes.append({"kind": kind, "ref": ref, "action": "unchanged" if ra else "create", "detail": off.title})

    in_feed = {(link.person, link.offering) for link in feed.enrolments}
    erp_of = {r.local_id: r.external_id for r in refs.values()} | {u.id: pid for pid, (a, u, _) in plan.items() if u is not None}
    not_in_feed = []
    for code in sorted({link.offering for link in feed.enrolments} & set(offerings)):
        for u in db.scalars(select(User).join(Enrollment, User.id == Enrollment.user_id)
                               .where(Enrollment.offering_id == offerings[code].id, Enrollment.status == "active")):
            if (erp_of.get(u.id), code) not in in_feed:
                not_in_feed.append({"offering": code, "learner": u.display_name, "erp_id": erp_of.get(u.id)})
    counts = {k: 0 for k in ("create", "link", "update", "unchanged")}
    for c in changes:
        counts[c["action"]] += 1
    counts["conflict"] = len(conflicts)
    return {"source": source, "feed_hash": feed_hash(feed, source, _last_sync(db, tid)), "counts": counts, "changes": changes, "conflicts": conflicts,
            "not_in_feed": not_in_feed, "_plan": plan, "_offerings": offerings, "_new_classes": new_classes, "_terms": terms,
            "_units": new_units, "_profiles": profiles}


def _published(db: Session, course: Course):
    """New classes start on the course's latest published version, if there is one."""
    from app.models import CourseVersion
    return db.scalar(select(CourseVersion.id).where(CourseVersion.course_id == course.id, CourseVersion.status == "published")
                     .order_by(CourseVersion.number.desc()).limit(1))


def _class_title(course: Course, c: ClassRow) -> str:
    return f"{course.title} · {c.term}" + (f" · Section {c.section}" if c.section else "")


class _Pending:
    """A class this feed will create; enough for preview lines."""
    def __init__(self, ref: str, pair: tuple):
        course, row = pair
        self.title, self.external_id = row.title.strip() or _class_title(course, row), ref


def apply(db: Session, tid, feed: Feed, source: str, expected_hash: str, user_id) -> tuple[ErpSync, bool]:
    """Returns (sync, replayed). A feed that differs from the previewed one is refused."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"erp:{tid}"})  # one sync per institution at a time
    done = db.scalar(select(ErpSync).where(ErpSync.tenant_id == tid, ErpSync.feed_hash == expected_hash))
    if done:
        return done, True
    h = feed_hash(feed, source, _last_sync(db, tid))
    if h != expected_hash:
        raise ValueError("feed_changed")
    pv = preview(db, tid, feed, source)
    now = datetime.now(UTC)
    cur = {(u.kind, u.external_id.upper()): u
           for u in db.scalars(select(OrgUnit).where(OrgUnit.tenant_id == tid, OrgUnit.kind.in_(("department", "programme"))))}
    for key, (un, parent) in pv["_units"].items():  # departments were ordered first
        pid = cur[("department", parent.upper())].id if parent else None
        if (u := cur.get(key)) is None:
            u = cur[key] = OrgUnit(tenant_id=tid, kind=un.kind, external_id=un.code.strip(), name=un.name.strip(), parent_id=pid)
            db.add(u)
            db.flush()
        else:
            u.name = un.name.strip()
            if pid:
                u.parent_id = pid
    for cid, (course, row) in pv["_new_classes"].items():
        term = pv["_terms"].get(row.term)
        if term is None:
            term = pv["_terms"][row.term] = Term(tenant_id=tid, external_id=row.term, name=row.term)
            db.add(term)
            db.flush()
        o = Offering(tenant_id=tid, external_id=cid, course_id=course.id, term_id=term.id, title=row.title.strip() or _class_title(course, row),
                     current_version_id=_published(db, course))
        db.add(o)
        db.flush()
        pv["_offerings"][cid] = o
    for row in feed.offerings:
        if row.id in pv["_offerings"] and row.id not in pv["_new_classes"] and row.title.strip():
            pv["_offerings"][row.id].title = row.title.strip()
    users: dict = {}
    for pid, (action, u, p) in pv["_plan"].items():
        if action == "conflict":
            continue
        if action == "create":
            u = User(tenant_id=tid, email=p.email.strip().lower(), display_name=p.name, is_demo=source == "fixture")
            db.add(u)
            db.flush()
        elif action in ("update", "link"):  # the ERP is the source of record for names
            u.display_name, u.email = p.name, p.email.strip().lower()
        if action in ("create", "update", "link"):
            u.profile = {**(u.profile or {}), **pv["_profiles"][pid]}
        if action in ("create", "link"):
            db.add(ExternalRef(tenant_id=tid, system="erp", kind="person", external_id=pid, local_id=u.id, synced_at=now))
        users[pid] = u
    for r in db.scalars(select(ExternalRef).where(ExternalRef.tenant_id == tid, ExternalRef.system == "erp", ExternalRef.kind == "person")):
        if r.external_id not in users:
            users[r.external_id] = db.get(User, r.local_id)
        r.synced_at = now
    bad = {(c["kind"], c["ref"]) for c in pv["conflicts"]}
    for link in feed.enrolments:
        off, u = pv["_offerings"].get(link.offering), users.get(link.person)
        if ("enrolment", f"{link.person} → {link.offering}") in bad or not off or not u:
            continue
        e = db.scalar(select(Enrollment).where(Enrollment.user_id == u.id, Enrollment.offering_id == off.id))
        if not e:
            db.add(Enrollment(tenant_id=tid, user_id=u.id, offering_id=off.id, version_id=off.current_version_id))
            db.flush()
        elif e.status != "active":
            e.status = "active"
    for link in feed.teaching:
        off, u = pv["_offerings"].get(link.offering), users.get(link.person)
        if ("teaching", f"{link.person} → {link.offering}") in bad or not off or not u:
            continue
        if not db.scalar(select(RoleAssignment).where(RoleAssignment.user_id == u.id, RoleAssignment.role == "faculty", RoleAssignment.offering_id == off.id)):
            db.add(RoleAssignment(tenant_id=tid, user_id=u.id, role="faculty", offering_id=off.id))
            db.flush()
    s = ErpSync(tenant_id=tid, feed_hash=h, source=source, status="applied", counts=pv["counts"], conflicts=pv["conflicts"], created_by=user_id)
    db.add(s)
    db.flush()
    return s, False

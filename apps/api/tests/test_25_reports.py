"""Step 25 · faculty and outcomes: hand-reconciled attainment, coverage and insufficient evidence, suppression, exports, cohort
analytics, inbox that reviews content instead of blaming learners, rubric evidence, audit and role boundaries.

Hand reconciliation for COT1 (items X1, X2, X3 worth 1 mark, X4 worth 2; released exams only):
  a  X1 ✓ X2 ✓ X3 ✓          3/3 = 100%  achieved
  b  X1 ✓ X2 ✗ X4 ✓ (+X2 ✓ later, counts once, latest)  4/4 = 100%  achieved
  c  X1 ✗ X2 ✗ X3 ✓          1/3 = 33.3% not achieved   (an unreleased exam with X4 ✓ is ignored)
  d  X1 ✓ X2 ✓ X3 ✗ X4 ✗     2/5 = 40%   not achieved
  e  X1 ✓ X4 ✓               3/3 = 100%  achieved
  f  X1 ✓                    1 piece     insufficient evidence
  g  nothing                             no evidence
  → enrolled 7, assessed 5, achieved 3, attainment 60.0% (target 60 → meets, level 3), coverage 5/7 = 71.4%, 16 evidence rows.
  POT = COT1 level 3 × strength 3 / 3 = 3.0; the COT2 link is unapproved and excluded."""
import csv
import io
import uuid
from datetime import timedelta

from pypdf import PdfReader
from sqlalchemy import func, select

from app import rules
from app.models import (Assignment, AuditLog, Course, Grade, Intervention, Outcome, OutcomeLink, Response, Submission)
from tests import factory as f
from tests.conftest import as_user
from tests.test_16_diagnostics import world
from tests.test_17_rules import NOW, attempt, item

API = "/api/v1"


def sample(db):
    o, v, u = world(db)
    t = db.get(type(o), o.id)
    from app.models import Tenant
    ten = db.get(Tenant, t.tenant_id)
    for k in "defg":
        u[k] = f.user(db, ten, f"{k}@a.example.org")
        f.enroll(db, u[k], o)
    for k in u:
        u[k].display_name = f"Learner {k.upper()} Demo"
    f.user(db, ten, "aud@a.example.org", role="auditor")
    other = f.offering(db, ten, code="C9")
    f.user(db, ten, "fac9@a.example.org", role="faculty", offering=other)
    f.user(db, ten, "fac@a.example.org", role="faculty", offering=o)
    for code, kind in (("COT1", "CO"), ("COT2", "CO"), ("POT", "PO")):
        db.add(Outcome(tenant_id=v.tenant_id, version_id=v.id, kind=kind, code=code, text=f"{code} statement"))
    db.add(OutcomeLink(tenant_id=v.tenant_id, version_id=v.id, co_code="COT1", po_code="POT", strength=3, approved=True))
    db.add(OutcomeLink(tenant_id=v.tenant_id, version_id=v.id, co_code="COT2", po_code="POT", strength=1, approved=False))
    X = {k: item(db, v, f"X{k}", "F5", "application", marks=2.0 if k == 4 else 1.0) for k in (1, 2, 3, 4)}
    for it in X.values():
        it.co_code = "COT1"
    db.flush()

    def exam(who, answers, released=True, later=0):
        a = attempt(db, u[who], o, v, [(X[k], ok) for k, ok in answers], kind="exam")
        a.state = {"released": released}
        for r in db.scalars(select(Response).where(Response.attempt_id == a.id)):
            r.created_at += timedelta(minutes=later)
        db.commit()
        return a

    exam("a", [(1, True), (2, True), (3, True)])
    exam("b", [(1, True), (2, False), (4, True)])
    exam("b", [(2, True)], later=5)
    exam("c", [(1, False), (2, False), (3, True)])
    exam("c", [(4, True)], released=False)
    exam("d", [(1, True), (2, True), (3, False), (4, False)])
    exam("e", [(1, True), (4, True)])
    exam("f", [(1, True)])
    pr = attempt(db, u["a"], o, v, [(X[1], False)])  # practice: coaching only, never attainment
    for r in db.scalars(select(Response).where(Response.attempt_id == pr.id)):
        r.created_at += timedelta(minutes=30)  # after the exam, so the exam answer is this learner's first
    db.commit()
    return o, v, u, other


def co(rep, code):
    return next(c for c in rep["cos"] if c["co"] == code)


def test_attainment_reconciles_by_hand(db):
    o, v, u, _ = sample(db)
    fac = as_user("fac@a.example.org")
    rep = fac.get(f"{API}/reports/attainment", params={"offering_id": str(o.id), "drill": "true"}).json()
    c1 = co(rep, "COT1")
    assert (c1["enrolled"], c1["assessed"], c1["achieved"], c1["insufficient"], c1["no_evidence"]) == (7, 5, 3, 1, 1)
    assert (c1["attainment_pct"], c1["coverage_pct"], c1["status"], c1["level"], c1["gap"]) == (60.0, 71.4, "meets_target", 3, 0.0)
    assert rep["evidence_rows"] == 16 and rep["provisional"] is True and "insufficient" in rep["formula"]
    by = {r["learner"]: r for r in c1["learners"]}
    names = {k: u[k].display_name for k in u}
    assert (by[names["b"]]["earned"], by[names["b"]]["possible"]) == (4.0, 4.0)  # repeated question counts once, latest answer
    assert by[names["c"]]["percent"] == 33.33 and by[names["c"]]["result"] == "not_achieved"  # unreleased exam ignored
    assert by[names["d"]]["percent"] == 40.0 and by[names["f"]]["result"] == "insufficient_evidence" and by[names["g"]]["result"] == "no_evidence"
    assert co(rep, "COT2")["status"] == "insufficient_evidence" and co(rep, "COT2")["attainment_pct"] is None
    pot = next(p for p in rep["pos"] if p["po"] == "POT")
    assert pot["value"] == 3.0 and pot["excluded"] == [{"co": "COT2", "reason": "link not approved"}]


def test_tiny_cohorts_are_suppressed_and_exports_are_protected_and_audited(db):
    o, v, u, _ = sample(db)
    course = db.get(Course, o.course_id)
    course.settings = {**(course.settings or {}), "attainment": {"min_cohort": 6}}
    db.commit()
    fac = as_user("fac@a.example.org")
    rep = fac.get(f"{API}/reports/attainment", params={"offering_id": str(o.id), "drill": "true"}).json()
    c1 = co(rep, "COT1")
    assert c1["status"] == "suppressed" and c1["achieved"] is None and c1["attainment_pct"] is None and "learners" not in c1
    assert "Fewer than 6" in c1["reason"] and c1["coverage_pct"] == 71.4
    course.settings = {}
    db.commit()
    r = fac.get(f"{API}/reports/attainment", params={"offering_id": str(o.id), "format": "csv"})
    assert r.headers["content-type"].startswith("text/csv") and r.headers["cache-control"] == "no-store" and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    row = next(x for x in rows if x and x[0] == "COT1")
    assert row[1:4] == ["meets_target", "7", "5"] and row[7:9] == ["3", "60.0"]
    pdf = fac.get(f"{API}/reports/attainment", params={"offering_id": str(o.id), "format": "pdf"})
    assert pdf.headers["content-type"] == "application/pdf"
    text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    assert "COT1: 3 of 5 assessed achieved = 60.0%" in text and "provisional" in text.lower()
    assert fac.get(f"{API}/reports/attainment", params={"offering_id": str(o.id), "format": "xls"}).json()["error"]["code"] == "bad_format"
    assert as_user("a@a.example.org").get(f"{API}/reports/attainment", params={"offering_id": str(o.id), "format": "csv"}).status_code == 404
    assert as_user("x@b.example.org").get(f"{API}/reports/attainment", params={"offering_id": str(o.id)}).status_code == 404
    assert as_user("fac9@a.example.org").get(f"{API}/reports/attainment", params={"offering_id": str(o.id)}).status_code == 404
    assert as_user("aud@a.example.org").get(f"{API}/reports/attainment", params={"offering_id": str(o.id)}).status_code == 200
    fmts = sorted(x.detail["format"] for x in db.scalars(select(AuditLog).where(AuditLog.action == "report.attainment")))
    assert fmts == ["csv", "json", "json", "pdf"]  # every successful view and export is audited (a refused format is not)


def test_cohort_view_and_inbox_review_content_not_learners(db):
    o, v, u, _ = sample(db)
    wrong = item(db, v, "Y1", "F6", "application")
    for k in "abc":
        a = attempt(db, u[k], o, v, [(wrong, False)])
        for r in db.scalars(select(Response).where(Response.attempt_id == a.id)):
            r.tag = "M-JOIN-FANOUT"
    db.commit()
    fac = as_user("fac@a.example.org")
    c = fac.get(f"{API}/faculty/cohorts/{o.id}").json()
    assert len(c["heatmap"]["learners"]) == 7 and c["learners"] == 7
    assert c["error_clusters"] == [{"node": "F6", "name": c["error_clusters"][0]["name"], "tag": "M-JOIN-FANOUT", "learners": 3, "share_pct": 43}]
    x1 = next(q for q in c["questions"] if q["external_id"] == "X1")
    assert x1["n"] == 6 and x1["facility"] == 0.83 and x1["discrimination"] is not None
    assert next(g for g in c["co_gap"] if g["co"] == "COT1")["gap"] == 0.0
    review = [i for i in c["inbox"] if i["kind"] == "content_review"]
    assert len(review) == 1 and "Review the explanation" in review[0]["title"] and review[0]["learner_id"] is None
    assert not any(u[k].display_name in review[0]["title"] for k in "abc")  # a class pattern never names learners
    fac.get(f"{API}/faculty/cohorts/{o.id}")
    assert db.scalar(select(func.count()).select_from(Intervention).where(Intervention.kind == "content_review")) == 1  # idempotent
    assert fac.put(f"{API}/faculty/interventions/{review[0]['id']}", json={"status": "dismissed", "note": "Example rewritten."}).json()["status"] == "dismissed"
    c2 = fac.get(f"{API}/faculty/cohorts/{o.id}").json()
    assert [i["status"] for i in c2["inbox"] if i["kind"] == "content_review"] == ["dismissed"]
    assert as_user("aud@a.example.org").put(f"{API}/faculty/interventions/{review[0]['id']}", json={"status": "open"}).status_code == 404
    assert as_user("fac9@a.example.org").get(f"{API}/faculty/cohorts/{o.id}").status_code == 404
    assert [x["id"] for x in as_user("fac9@a.example.org").get(f"{API}/faculty/cohorts").json()] != [str(o.id)]
    assert str(o.id) in [x["id"] for x in fac.get(f"{API}/faculty/cohorts").json()]


def test_individual_view_is_scoped_and_audited(db):
    o, v, u, _ = sample(db)
    fac = as_user("fac@a.example.org")
    r = fac.get(f"{API}/faculty/cohorts/{o.id}/learners/{u['a'].id}").json()
    kinds = sorted(t["kind"] for t in r["timeline"])
    assert kinds == ["exam", "practice"] and r["learner"]["name"] == u["a"].display_name and r["nodes"]
    assert fac.get(f"{API}/faculty/cohorts/{o.id}/learners/{uuid.uuid4()}").status_code == 404
    assert as_user("b@a.example.org").get(f"{API}/faculty/cohorts/{o.id}/learners/{u['a'].id}").status_code == 404
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "evidence.access", AuditLog.target_type == "learner")) == 1


def test_released_rubric_grades_become_coaching_evidence(db):
    o, v, u, _ = sample(db)
    lab = db.scalar(select(Assignment).where(Assignment.version_id == v.id, Assignment.external_id == "LAB-JOINS"))
    sub = Submission(tenant_id=v.tenant_id, assignment_id=lab.id, user_id=u["a"].id, offering_id=o.id, revision=1, status="graded", created_at=NOW,
                     updated_at=NOW, submitted_at=NOW)
    db.add(sub)
    db.flush()
    g = Grade(tenant_id=v.tenant_id, submission_id=sub.id, criteria=[{"id": "t1", "score": 3, "max": 3}, {"id": "t2", "score": 0, "max": 2}], total=3,
              out_of=5, status="draft", updated_at=NOW)
    db.add(g)
    db.commit()
    inp, _ = rules.gather(db, u["a"].id, v.id, "W3.1", now=NOW)
    assert not [e for e in inp["evidence"] if e["id"].startswith("grade:")]  # unreleased grades are not evidence
    g.status = "released"
    db.commit()
    inp, _ = rules.gather(db, u["a"].id, v.id, "W3.1", now=NOW)
    ev = sorted((e["item"].split(":")[-1], e["correct"], e["context"]) for e in inp["evidence"] if e["id"].startswith("grade:"))
    assert ev == [("t1", True, "assignment"), ("t2", False, "assignment")]

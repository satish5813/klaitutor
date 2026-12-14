"""Step 21 · assignments and labs: isolated runs, redacted hidden checks, files, grading and corrections."""
import uuid

import pytest
from sqlalchemy import func, select

from app import runner, scoring
from app.config import settings
from app.models import Assignment, AuditLog, Grade, Item, Run
from tests.conftest import as_user
from tests.test_16_diagnostics import world

API = "/api/v1"
GOOD_T1 = "select c.name, count(o.id) from customers c left join orders o on o.customer_id = c.id group by c.id, c.name"
INNER_T1 = "select c.name, count(*) from customers c join orders o on o.customer_id = c.id group by c.id, c.name"
GOOD_T2 = "select c.name from customers c left join orders o on o.customer_id = c.id where o.id is null"


@pytest.fixture(autouse=True)
def _fresh_runner_status():
    runner._health.update(at=0.0, value=None)
    yield
    runner._health.update(at=0.0, value=None)


def asg(db, v, ext) -> Assignment:
    return db.scalar(select(Assignment).where(Assignment.version_id == v.id, Assignment.external_id == ext))


def run(cl, o, a, task, q):
    return cl.post(f"{API}/assignments/{a.id}/runs", json={"offering_id": str(o.id), "task_id": task, "query": q})


def test_lab_runs_valid_and_invalid_joins_with_hidden_checks_redacted(db):
    o, v, _ = world(db)
    a, lab = as_user("a@a.example.org"), asg(db, v, "LAB-JOINS")
    lst = a.get(f"{API}/offerings/{o.id}/assignments", params={"kind": "lab"}).json()
    assert [x["title"] for x in lst["items"]] == [lab.title] and lst["runner"]["available"] is True
    d = a.get(f"{API}/assignments/{lab.id}", params={"offering_id": str(o.id)}).json()
    t1 = d["tasks"][0]
    assert "expected_query" not in str(d) and all(("setup" in g) == g["visible"] for g in t1["groups"])
    ok = run(a, o, lab, "t1", GOOD_T1).json()
    assert ok["status"] == "passed" and all(g["passed"] for g in ok["groups"]) and ok["remediation"] == []
    bad = run(a, o, lab, "t1", INNER_T1).json()
    vis = next(g for g in bad["groups"] if g["visible"])
    hidden = [g for g in bad["groups"] if not g["visible"]]
    assert bad["status"] == "failed" and vis["passed"] is False and vis["rows"] == [["Asha", 2]] and vis["expected_rows"] == 2
    assert {h["id"]: h["passed"] for h in hidden} == {"nobody_missing": True, "many_orders": False}
    assert all(set(h) == {"id", "label", "visible", "passed"} for h in hidden)  # hidden fixtures, rows and errors never reach the learner
    assert bad["remediation"][0]["node"] == "W3.1" and "LEFT JOIN" in bad["remediation"][0]["text"]  # failed groups map to remediation
    syntax = run(a, o, lab, "t1", "select name frm customers").json()
    assert syntax["status"] == "error" and "syntax" in next(g for g in syntax["groups"] if g["visible"])["error"]
    write = run(a, o, lab, "t1", "delete from orders").json()
    assert write["status"] == "error" and next(g for g in write["groups"] if g["visible"])["code"] == "invalid"
    stored = db.scalars(select(Run).where(Run.task_id == "t1")).all()
    assert len(stored) == 4 and any("setup" not in g and not g["visible"] and "rows" in g for r in stored for g in r.groups)  # staff keep detail


def test_runaway_query_times_out(db):
    o, v, _ = world(db)
    r = run(as_user("a@a.example.org"), o, asg(db, v, "LAB-JOINS"), "t1",
            "with recursive r(x) as (select 1 union all select x + 1 from r) select count(*) from r").json()
    assert r["status"] == "timeout" and "too long" in next(g for g in r["groups"] if g["visible"])["error"]


def test_unavailable_or_unisolated_runner_disables_execution(db, monkeypatch):
    o, v, _ = world(db)
    a, lab = as_user("a@a.example.org"), asg(db, v, "LAB-JOINS")
    monkeypatch.setattr(settings, "code_runner_url", "http://127.0.0.1:9")  # nothing listens here
    r = run(a, o, lab, "t1", GOOD_T1)
    assert r.status_code == 503 and r.json()["error"]["code"] == "runner_unavailable"
    assert "coding" not in scoring.auto_types()  # coding questions leave diagnostics and practice instead of being run elsewhere
    coding = db.scalar(select(Item).where(Item.type == "coding"))
    assert scoring.score(coding, {"value": GOOD_T2}, None) == {"correct": None, "tag": "runner_unavailable"}

    class Unisolated:
        def json(self):
            return {"ok": True, "languages": ["sql"], "isolation": {"process_limits": False}}
    monkeypatch.setattr(runner.httpx, "get", lambda *a, **k: Unisolated())
    runner._health.update(at=0.0, value=None)
    st = a.get(f"{API}/assignments/{lab.id}", params={"offering_id": str(o.id)}).json()["runner"]
    assert st["available"] is False and "not isolated" in st["reason"]
    assert run(a, o, lab, "t1", GOOD_T1).json()["error"]["code"] == "runner_unavailable"
    assert db.scalar(select(func.count()).select_from(Run)) == 0


def test_lab_submit_grading_and_faculty_correction(db):
    o, v, u = world(db)
    a, lab = as_user("a@a.example.org"), asg(db, v, "LAB-JOINS")
    run(a, o, lab, "t1", INNER_T1)
    sub = a.put(f"{API}/assignments/{lab.id}/draft", json={"offering_id": str(o.id), "text": "LEFT JOIN keeps customers without orders."}).json()
    assert a.post(f"{API}/submissions/{sub['id']}/submit").json()["error"]["code"] == "incomplete"
    run(a, o, lab, "t2", GOOD_T2)
    done = a.post(f"{API}/submissions/{sub['id']}/submit").json()
    assert done["status"] == "submitted" and len([r for r in done["runs"] if r["final"]]) == 2
    co = as_user("staff@a.example.org")
    queue = co.get(f"{API}/faculty/grading", params={"offering_id": str(o.id)}).json()
    assert [q["id"] for q in queue] == [sub["id"]]
    view = co.get(f"{API}/faculty/submissions/{sub['id']}").json()
    assert view["suggested"] == {"t1": 1.0, "t2": 2.0} and view["assignment"]["viva"] is True
    assert any("rows" in g and not g["visible"] for r in view["runs"] for g in r["groups"])  # staff see hidden detail
    crit = lambda t1, t2, e: [{"id": "t1", "score": t1}, {"id": "t2", "score": t2}, {"id": "explain", "score": e}]  # noqa: E731
    assert co.put(f"{API}/faculty/submissions/{sub['id']}/grade", json={"criteria": crit(4, 2, 1)}).json()["error"]["code"] == "score_too_high"
    assert co.put(f"{API}/faculty/submissions/{sub['id']}/grade", json={"criteria": crit(1, 2, 1)[:2]}).json()["error"]["code"] == "criteria_mismatch"
    assert a.get(f"{API}/assignments/{lab.id}", params={"offering_id": str(o.id)}).json()["submissions"][0]["grade"] is None
    co.put(f"{API}/faculty/submissions/{sub['id']}/grade", json={"criteria": crit(1, 2, 1), "release": True, "feedback": "Count o.id, not *.",
                                                                 "annotations": [{"criterion": "t1", "quote": "count(*)", "comment": "Counts the NULL row"}]})
    mine = a.get(f"{API}/assignments/{lab.id}", params={"offering_id": str(o.id)}).json()["submissions"][0]
    assert mine["status"] == "graded" and mine["grade"]["total"] == 4 and mine["grade"]["annotations"][0]["quote"] == "count(*)"
    assert co.put(f"{API}/faculty/submissions/{sub['id']}/grade", json={"criteria": crit(2, 2, 1)}).json()["error"]["code"] == "reason_required"
    co.put(f"{API}/faculty/submissions/{sub['id']}/grade", json={"criteria": crit(2, 2, 1), "reason": "Hidden check was too strict on ordering"})
    g = db.scalar(select(Grade))
    db.refresh(g)
    assert g.total == 5 and g.history[0]["previous"] == 4 and g.status == "released"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "grade.correct")) == 1
    seen = a.get(f"{API}/assignments/{lab.id}", params={"offering_id": str(o.id)}).json()["submissions"][0]["grade"]
    assert seen["total"] == 5 and seen["history"][0]["reason"].startswith("Hidden") and "by" not in seen["history"][0]


def test_file_uploads_and_permission_boundaries(db):
    o, v, u = world(db)
    a, case = as_user("a@a.example.org"), asg(db, v, "CASE-FUNNEL")
    sub = a.put(f"{API}/assignments/{case.id}/draft", json={"offering_id": str(o.id), "text": "Views to carts leaks most."}).json()
    up = lambda name, data: a.post(f"{API}/submissions/{sub['id']}/files", files={"file": (name, data)})  # noqa: E731
    ok = up("working.csv", b"stage,count\nvisits,12000\n").json()
    fid = ok["files"][0]["id"]
    assert "key" not in str(ok["files"])  # storage keys stay server-side
    assert up("tool.csv", b"MZ\x90\x00binary").json()["error"]["code"] == "file_type"
    assert up("photo.pdf", b"\x89PNG\r\n\x1a\nxxxx").json()["error"]["code"] == "file_type"  # content must match the extension
    url = f"{API}/submissions/{sub['id']}/files/{fid}"
    assert a.get(url).content.startswith(b"stage,count")
    co = as_user("staff@a.example.org")
    assert co.get(url).status_code == 404  # drafts are private
    assert as_user("b@a.example.org").get(url).status_code == 404
    assert as_user("x@b.example.org").get(url).status_code == 404
    a.post(f"{API}/submissions/{sub['id']}/submit")
    assert up("late.csv", b"a,b\n").json()["error"]["code"] == "not_draft"
    r = co.get(url)
    assert r.status_code == 200 and r.headers["content-disposition"].startswith("attachment") and r.headers["x-content-type-options"] == "nosniff"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "evidence.access")) == 1
    assert as_user("b@a.example.org").get(f"{API}/faculty/submissions/{sub['id']}").status_code == 404
    write = asg(db, v, "WRITE-COUNT")
    s2 = a.put(f"{API}/assignments/{write.id}/draft", json={"offering_id": str(o.id), "text": "x"}).json()
    assert a.post(f"{API}/submissions/{s2['id']}/files", files={"file": ("a.txt", b"hi")}).json()["error"]["code"] == "files_not_accepted"


def test_revisions_and_advisory_ai_feedback(db, monkeypatch):
    o, v, u = world(db)
    a, w = as_user("a@a.example.org"), asg(db, v, "WRITE-COUNT")
    s1 = a.put(f"{API}/assignments/{w.id}/draft", json={"offering_id": str(o.id), "text": "COUNT(*) counts the NULL row for Bala."}).json()
    assert a.post(f"{API}/submissions/{s1['id']}/ai-feedback").json()["error"]["code"] == "ai_unavailable"  # AI off by default
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    fb = a.post(f"{API}/submissions/{s1['id']}/ai-feedback").json()
    assert fb["ai_feedback"]["advisory"] is True and fb["grade"] is None and db.scalar(select(func.count()).select_from(Grade)) == 0
    a.post(f"{API}/submissions/{s1['id']}/submit")
    assert a.put(f"{API}/assignments/{w.id}/draft", json={"offering_id": str(o.id), "text": "more"}).json()["error"]["code"] == "already_submitted"
    co = as_user("staff@a.example.org")
    co.put(f"{API}/faculty/submissions/{s1['id']}/grade", json={"criteria": [{"id": "accuracy", "score": 1}, {"id": "evidence", "score": 0}],
                                                                 "release": True, "allow_revision": True, "feedback": "Name the rows."})
    d = a.get(f"{API}/assignments/{w.id}", params={"offering_id": str(o.id)}).json()
    assert d["submissions"][0]["status"] == "returned" and d["can_revise"] is True
    s2 = a.put(f"{API}/assignments/{w.id}/draft", json={"offering_id": str(o.id)}).json()
    assert s2["revision"] == 2 and s2["text"].startswith("COUNT(*)")  # a revision starts from the previous work
    case = asg(db, v, "CASE-FUNNEL")  # one revision allowed
    c1 = a.put(f"{API}/assignments/{case.id}/draft", json={"offering_id": str(o.id), "text": "memo"}).json()
    a.post(f"{API}/submissions/{c1['id']}/submit")
    rc = [{"id": "computation", "score": 1}, {"id": "diagnosis", "score": 1}, {"id": "action", "score": 0}]
    co.put(f"{API}/faculty/submissions/{c1['id']}/grade", json={"criteria": rc, "release": True, "allow_revision": True})
    c2 = a.put(f"{API}/assignments/{case.id}/draft", json={"offering_id": str(o.id), "text": "memo v2"}).json()
    a.post(f"{API}/submissions/{c2['id']}/submit")
    co.put(f"{API}/faculty/submissions/{c2['id']}/grade", json={"criteria": rc, "release": True, "allow_revision": True})
    assert a.put(f"{API}/assignments/{case.id}/draft", json={"offering_id": str(o.id), "text": "v3"}).json()["error"]["code"] == "no_revisions_left"


def test_assignment_role_boundaries(db):
    o, v, u = world(db)
    lab, w = asg(db, v, "LAB-JOINS"), asg(db, v, "WRITE-COUNT")
    co, a, b = as_user("staff@a.example.org"), as_user("a@a.example.org"), as_user("b@a.example.org")
    assert co.put(f"{API}/assignments/{w.id}/draft", json={"offering_id": str(o.id), "text": "x"}).json()["error"]["code"] == "learners_only"
    s = a.put(f"{API}/assignments/{w.id}/draft", json={"offering_id": str(o.id), "text": "x"}).json()
    assert b.post(f"{API}/submissions/{s['id']}/submit").status_code == 404
    assert as_user("x@b.example.org").get(f"{API}/assignments/{w.id}", params={"offering_id": str(o.id)}).status_code == 404
    assert a.put(f"{API}/assignments/{lab.id}/draft", json={"offering_id": str(o.id), "answers": {"t9": "select 1"}}).json()["error"]["code"] == "unknown_task"
    assert run(a, o, w, "t1", "select 1").status_code == 404
    assert a.get(f"{API}/assignments/{uuid.uuid4()}", params={"offering_id": str(o.id)}).status_code == 404
    assert a.get(f"{API}/faculty/grading", params={"offering_id": str(o.id)}).status_code == 404
    assert a.put(f"{API}/faculty/submissions/{s['id']}/grade", json={"criteria": []}).status_code == 404
    assert co.get(f"{API}/faculty/submissions/{s['id']}").status_code == 404  # still a draft

"""Controlled module test: pass mark, results wait for release, prepare (topic quiz) before a retake, teacher unlock."""
from datetime import UTC, datetime, timedelta

from app.models import Attempt, Blueprint, CourseVersion
from tests.conftest import as_user
from tests.test_16_diagnostics import world

API = "/api/v1"


def _setup(db):
    o, _, _ = world(db)
    v = db.get(CourseVersion, o.current_version_id)
    test = Blueprint(tenant_id=v.tenant_id, version_id=v.id, external_id="T-MOD", title="Module test", kind="module", controlled=True,
                     cells=[{"knowledge_id": "W3.1", "type": "mcq", "count": 2}, {"knowledge_id": "W7.2", "type": "mcq", "count": 2}],
                     total_marks=4, duration_min=30, max_attempts=3, settings={"retake": {"pass_percent": 50, "quiz_percent": 60}})
    quiz = Blueprint(tenant_id=v.tenant_id, version_id=v.id, external_id="Q-W3.1", title="Topic quiz", kind="topic", controlled=False,
                     cells=[{"knowledge_id": "W3.1", "type": "mcq", "count": 2}], total_marks=2, max_attempts=None)
    db.add_all([test, quiz])
    db.commit()
    return o, test, quiz


def _take_blank(cl, o, bp):
    s = cl.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(bp.id)}).json()
    return cl.post(f"{API}/sessions/{s['id']}/submit").json()


def _row(cl, o, bp):
    return next(i for i in cl.get(f"{API}/offerings/{o.id}/assessments").json()["items"] if i["id"] == str(bp.id))


def test_fail_waits_for_release_then_prepare_then_retake(db):
    o, test, quiz = _setup(db)
    a, staff = as_user("a@a.example.org"), as_user("staff@a.example.org")
    assert _row(a, o, test)["retake"]["state"] == "not_taken"
    _take_blank(a, o, test)  # nothing answered: 0 %
    r = a.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(test.id)}).json()
    assert r["error"]["code"] == "result_pending"
    assert staff.post(f"{API}/faculty/offerings/{o.id}/tests/{test.id}/release").json()["released"] == 1
    rt = _row(a, o, test)["retake"]
    assert rt["state"] == "prepare" and rt["percent"] == 0
    prep = {x["node"]: x for x in rt["prepare"]}
    assert prep["W3.1"]["quiz_id"] == str(quiz.id) and not prep["W3.1"]["done"]
    assert prep["W7.2"]["quiz_id"] is None and prep["W7.2"]["done"]  # no quiz for that topic: listed, never blocks
    r = a.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(test.id)}).json()
    assert r["error"]["code"] == "prepare_first" and "W3.1" not in r["error"]["message"]  # names, not codes
    # a quiz below the bar does not open it; one at the bar does
    last = db.query(Attempt).filter(Attempt.blueprint_id == test.id).one()
    for pct in (40, 80):
        at = datetime.now(UTC) + timedelta(seconds=pct)
        db.add(Attempt(tenant_id=last.tenant_id, user_id=last.user_id, offering_id=o.id, version_id=last.version_id, kind="set", blueprint_id=quiz.id,
                       status="finished", started_at=at, finished_at=at, updated_at=at, state={"result": {"percent": pct}}))
        db.commit()
        done = _row(a, o, test)["retake"]
        assert done["state"] == ("prepare" if pct == 40 else "ready")
    s = a.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(test.id)}).json()
    assert s["status"] == "in_progress"


def test_teacher_can_open_a_retake_with_a_reason(db):
    o, test, _ = _setup(db)
    b, staff = as_user("b@a.example.org"), as_user("staff@a.example.org")
    _take_blank(b, o, test)
    staff.post(f"{API}/faculty/offerings/{o.id}/tests/{test.id}/release")
    res = staff.get(f"{API}/faculty/offerings/{o.id}/tests/{test.id}/results").json()
    row = res["learners"][0]
    assert row["percent"] == 0 and row["released"] and row["retake"]["state"] == "prepare"
    url = f"{API}/faculty/offerings/{o.id}/tests/{test.id}/learners/{row['user_id']}/unlock"
    assert staff.post(url, json={"reason": ""}).status_code == 422
    assert staff.post(url, json={"reason": "Was unwell on the day"}).json()["state"] == "ready"
    assert staff.post(url, json={"reason": "again"}).json()["error"]["code"] == "nothing_to_unlock"
    assert b.post(url, json={"reason": "let me in"}).status_code == 404  # learners cannot unlock themselves
    assert b.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(test.id)}).json()["status"] == "in_progress"

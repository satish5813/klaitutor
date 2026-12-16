"""Prerequisite readiness before a course: a check per prerequisite subject, weak topics studied like course topics,
course work waits until then (notes stay open), and a teacher can waive it with a reason."""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import Attempt, Course, Item, KnowledgeState, Offering, Response
from tests.conftest import as_user
from tests.test_16_diagnostics import answer, world

API = "/api/v1"


def _setup(db):
    o, v, users = world(db)
    c = db.get(Course, db.get(Offering, o.id).course_id)
    c.settings = {**(c.settings or {}), "readiness": {"required": True}}
    db.commit()
    return o, v, users


def _check(db, cl, o, subject, weak: str | None):
    s = cl.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": subject["blueprint_id"]}).json()
    assert s["status"] == "in_progress" and len(s["questions"]) == subject["questions"]
    for q in s["questions"]:
        r = cl.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": q["id"], "answer": answer(db, q, q["node"] != weak)})
        assert r.status_code == 200
    return cl.post(f"{API}/sessions/{s['id']}/submit").json()


def test_check_finds_weak_topics_and_course_waits(db):
    o, v, _ = _setup(db)
    a = as_user("a@a.example.org")
    st = a.get(f"{API}/offerings/{o.id}/readiness").json()
    assert st["state"] == "not_taken" and len(st["subjects"]) >= 1
    subs = st["subjects"]
    assert all(s["questions"] == 2 * len(s["topics"]) and s["topics"] for s in subs)
    weak = subs[0]["topics"][0]
    # the check is not a quiz on the coursework page
    assert all(i["kind"] != "readiness" for i in a.get(f"{API}/offerings/{o.id}/assessments").json()["items"])
    # course practice waits; a prerequisite topic itself does not
    r = a.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()
    assert r["error"]["code"] == "prerequisites_first" and subs[0]["name"] in r["error"]["message"]
    assert a.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": weak["node"], "kind": "ladder"}).status_code == 200

    for sub in subs:
        _check(db, a, o, sub, weak["node"])
    st = a.get(f"{API}/offerings/{o.id}/readiness").json()
    topics = {t["node"]: t for s in st["subjects"] for t in s["topics"]}
    assert st["state"] == "prepare" and topics[weak["node"]]["result"] == "gap" and not topics[weak["node"]]["done"]
    asked = sum(sub["questions"] for sub in subs)
    assert st["knowledge_percent"] == round(100 * (asked - 2) / asked)  # the two questions on the weak topic missed
    assert all(t["result"] == "ready" and t["done"] for n, t in topics.items() if n != weak["node"])
    r = a.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()
    assert r["error"]["code"] == "prerequisites_first" and r["error"]["message"].endswith(f"first: {weak['name']}.")

    # practice on the weak topic after the check, and the rule engine showing it, opens the course
    check = db.scalar(select(Attempt).where(Attempt.blueprint_id == uuid.UUID(st["subjects"][0]["blueprint_id"]), Attempt.status == "finished"))
    later = check.finished_at + timedelta(seconds=5)
    it = db.scalar(select(Item).where(Item.version_id == v.id, Item.knowledge_ids.contains([weak["node"]])))
    ladder = db.scalar(select(Attempt).where(Attempt.user_id == check.user_id, Attempt.kind == "ladder"))
    db.add(Response(tenant_id=v.tenant_id, attempt_id=ladder.id, user_id=check.user_id, version_id=v.id, item_id=it.id, item_revision=1,
                    node_id=weak["node"], answer={}, correct=True, btl=2, created_at=later))
    ks = db.scalar(select(KnowledgeState).where(KnowledgeState.user_id == check.user_id, KnowledgeState.node_id == weak["node"]))
    if ks is None:
        ks = KnowledgeState(tenant_id=v.tenant_id, user_id=check.user_id, version_id=v.id, node_id=weak["node"])
        db.add(ks)
    ks.status, ks.updated_at = "developing", datetime.now(UTC)
    db.commit()
    assert a.get(f"{API}/offerings/{o.id}/readiness").json()["state"] == "ready"
    assert a.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1"}).status_code == 200


def test_teacher_waives_with_a_reason(db):
    o, _, users = _setup(db)
    b, staff = as_user("b@a.example.org"), as_user("staff@a.example.org")
    assert b.get(f"{API}/offerings/{o.id}/readiness").json()["state"] == "not_taken"
    rows = {r["name"]: r for r in staff.get(f"{API}/faculty/offerings/{o.id}/readiness").json()["learners"]}
    assert rows[users["b"].display_name]["state"] == "not_taken"
    url = f"{API}/faculty/offerings/{o.id}/readiness/learners/{users['b'].id}/waive"
    assert staff.post(url, json={"reason": ""}).status_code == 422
    assert b.post(url, json={"reason": "Shown in the bridge course"}).status_code == 404
    assert staff.post(url, json={"reason": "Shown in the bridge course"}).json()["state"] == "waived"
    assert staff.post(url, json={"reason": "again"}).json()["error"]["code"] == "nothing_to_waive"
    assert b.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1"}).status_code == 200


def test_course_can_limit_the_subjects_checked(db):
    o, _, _ = _setup(db)
    a = as_user("a@a.example.org")
    first = a.get(f"{API}/offerings/{o.id}/readiness").json()["subjects"][0]
    c = db.get(Course, db.get(Offering, o.id).course_id)
    c.settings = {**c.settings, "readiness": {"required": True, "subjects": [first["id"]]}}
    db.commit()
    st = a.get(f"{API}/offerings/{o.id}/readiness").json()
    assert [x["id"] for x in st["subjects"]] == [first["id"]] and st["knowledge_percent"] is None

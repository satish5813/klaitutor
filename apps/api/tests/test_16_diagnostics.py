"""Step 16 · diagnostics: prior evidence, screening, upstream tracing, plans, interruption, boundaries."""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app import curriculum
from app.content.seed import seed_content
from app.models import Course, CourseVersion, Decision, Item, KnowledgeState, PriorEvidence, TopicEquivalence
from tests import factory as f
from tests.conftest import as_user
from tests.test_05_07_curriculum import SPEC

API = "/api/v1"


def world(db):
    t = f.tenant(db)
    o = f.offering(db, t)
    v = db.get(CourseVersion, o.current_version_id)
    curriculum.import_course_json(db, v, SPEC)
    seed_content(db, v)
    users = {}
    for k in ("a", "b", "c"):
        users[k] = f.user(db, t, f"{k}@a.example.org")
        f.enroll(db, users[k], o)
    f.user(db, t, "staff@a.example.org", role="coordinator")
    f.user(db, f.tenant(db, "uni-b"), "x@b.example.org")
    db.commit()
    return o, v, users


def answer(db, q, right: bool) -> dict:
    it = db.get(Item, uuid.UUID(q["id"]))
    sc = it.scoring
    if it.type in ("mcq", "multi"):
        good = sc["key"]
        return {"value": good if right else [next(i for i in range(len(it.stem["options"])) if i not in good)]}
    if it.type == "numeric":
        if not right:
            return {"value": "-999"}
        if sc.get("params"):
            import re
            nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", q["stem"]["text"])]
            return {"value": str(round(nums[0] / nums[1] * 100, 2))}
        return {"value": str(sc["answer"])}
    return {"value": sc["expected_query"] if right else "select 1"}


def run(db, client, o, node, plan: dict[str, list[bool]]):
    """Answer each probe by node from `plan` (consumed in order); return the finished attempt."""
    a = client.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": node}).json()
    seen = []
    while a["question"]:
        q = a["question"]
        seen.append((q["node"], q["purpose"]))
        assert "scoring" not in q and "key" not in q["stem"] and "answer" not in q["stem"] and "expected_query" not in str(q)
        right = plan[q["node"]].pop(0)
        r = client.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q["id"], "answer": answer(db, q, right)})
        assert r.status_code == 200 and r.json()["saved"] and "correct" not in r.json()
        a = r.json()
    done = client.post(f"{API}/attempts/{a['id']}/finish").json()
    return done, seen


def test_joins_gap_traces_to_foreign_keys(db):
    o, v, u = world(db)
    done, seen = run(db, as_user("a@a.example.org"), o, "W3.1", {"W3.1": [False, False], "F4": [False, False], "F3": [True]})
    assert [n for n, _ in seen] == ["W3.1", "W3.1", "F4", "F4", "F3"] and seen[-1][1] == "Checking a building block"
    res = done["result"]
    assert res["earliest_gap"] == ["F4"] and res["steps"][0]["node"] == "F4" and res["steps"][0]["action"] == "support"
    assert res["steps"][-1]["node"] == "W3.1" and res["return_to"] == {"node": "W3.1"}
    assert {s["node"] for s in res["skip"]} == {"F3"}  # correct independent skill: no repeat instruction
    st = {s.node_id: s.status for s in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == u["a"].id))}
    assert st == {"W3.1": "support", "F4": "support", "F3": "developing"}
    d = db.scalar(select(Decision).where(Decision.user_id == u["a"].id, Decision.node_id == "F4"))
    assert d.reason_code == "diag_gap_earliest" and d.policy_version == "diag-v1" and len(d.snapshot["responses"]) == 2
    assert "a@a.example.org" not in str(d.snapshot)  # pseudonymous
    replay = as_user("a@a.example.org").get(f"{API}/me/decisions/{d.id}").json()["replay"]
    assert replay == {"matches": True, "output": {"status": "support"}}
    m = as_user("a@a.example.org").get(f"{API}/offerings/{o.id}/my-map").json()
    w31 = next(n for n in m["nodes"] if n["id"] == "W3.1")
    assert w31["unmet"] == ["F4"] and w31["action"]["node"] == "F4"


def test_two_learners_get_different_plans_and_one_slip_is_not_a_gap(db):
    o, _, u = world(db)
    a, _ = run(db, as_user("a@a.example.org"), o, "W3.1", {"W3.1": [False, False], "F4": [False, False], "F3": [True]})
    b, seen = run(db, as_user("b@a.example.org"), o, "W3.1", {"W3.1": [True], "F4": [False, True]})
    assert [n for n, _ in seen] == ["W3.1", "F4", "F4"]  # F3 never asked: nothing pointed there
    assert b["result"]["steps"] == [{"node": "W3.1", "action": "practice", "reason": b["result"]["steps"][0]["reason"]}]
    assert a["result"]["steps"] != b["result"]["steps"]
    nodes = {n["id"]: n["result"] for n in b["result"]["nodes"]}
    assert nodes == {"W3.1": "correct", "F4": "mixed", "F3": "not_asked"}
    st = {s.node_id: s.status for s in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == u["b"].id))}
    assert st == {"W3.1": "developing", "F4": "learning"}  # F3 untouched: missing data is not failure


def test_prior_evidence_unknown_absent_stale_confirmed(db):
    o, v, u = world(db)
    course = db.get(Course, o.course_id)
    now = datetime.now(UTC)
    db.add_all([TopicEquivalence(tenant_id=course.tenant_id, course_code="DB101", topic="keys.primary", course_id=course.id, node_id="F3", approved=True),
                TopicEquivalence(tenant_id=course.tenant_id, course_code="DB101", topic="keys.foreign", course_id=course.id, node_id="F4", approved=True),
                TopicEquivalence(tenant_id=course.tenant_id, course_code="DB101", topic="joins", course_id=course.id, node_id="W3.1", approved=False)])
    c = u["c"]
    def prior(topic, days):
        return PriorEvidence(tenant_id=c.tenant_id, user_id=c.id, course_code="DB101", topic=topic, result="mastered", observed_at=now - timedelta(days=days))
    db.add_all([prior("keys.primary", 30), prior("keys.foreign", 900), prior("joins", 0)])
    db.commit()
    cl = as_user("c@a.example.org")
    ov = cl.get(f"{API}/diagnostic", params={"offering_id": str(o.id), "node": "W3.1"}).json()
    assert {n["id"]: n["prior"] for n in ov["chain"]} == {"W3.1": "unknown", "F4": "stale", "F3": "claimed"}  # unapproved equivalence ignored
    assert all(n["questions"] > 0 for n in ov["chain"])
    done, seen = run(db, cl, o, "W3.1", {"F3": [True], "W3.1": [True], "F4": [True]})
    assert seen[0] == ("F3", "Confirming something you learned before")
    assert {n["id"]: n["prior"] for n in done["result"]["nodes"]} == {"W3.1": "unknown", "F4": "stale", "F3": "confirmed"}
    db.add(PriorEvidence(tenant_id=c.tenant_id, user_id=c.id, course_code="DB101", topic="keys.foreign", result="not_shown", observed_at=now))
    db.commit()
    ov = cl.get(f"{API}/diagnostic", params={"offering_id": str(o.id), "node": "W3.1"}).json()
    assert {n["id"]: n["prior"] for n in ov["chain"]}["F4"] == "absent"


def test_interrupted_session_resumes_and_early_finish_is_not_failure(db):
    o, _, u = world(db)
    cl = as_user("a@a.example.org")
    a = cl.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1", "return_to": {"node": "W3.1", "format": "slides"}}).json()
    q1 = a["question"]
    a2 = cl.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q1["id"], "answer": answer(db, q1, False)}).json()
    again = cl.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()
    assert again["id"] == a["id"] and again["question"]["id"] == a2["question"]["id"] and again["progress"]["answered"] == 1
    ov = cl.get(f"{API}/diagnostic", params={"offering_id": str(o.id), "node": "W3.1"}).json()
    assert ov["in_progress"] == a["id"]
    done = cl.post(f"{API}/attempts/{a['id']}/finish").json()
    assert done["status"] == "finished" and done["result"]["return_to"] == {"node": "W3.1", "format": "slides"}
    assert db.scalar(select(KnowledgeState).where(KnowledgeState.user_id == u["a"].id)) is None  # one wrong answer decides nothing
    assert cl.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q1["id"], "answer": {"value": [1]}}).json()["error"]["code"] == "attempt_closed"


def test_diagnostic_boundaries(db):
    o, _, _ = world(db)
    a = as_user("a@a.example.org").post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()
    other = as_user("b@a.example.org")
    assert other.get(f"{API}/attempts/{a['id']}").status_code == 404
    assert other.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": a["question"]["id"], "answer": {"value": [1]}}).status_code == 404
    assert as_user("x@b.example.org").get(f"{API}/attempts/{a['id']}").status_code == 404
    staff = as_user("staff@a.example.org")
    assert staff.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()["error"]["code"] == "learners_only"
    me = as_user("a@a.example.org")
    bad = me.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": str(uuid.uuid4()), "answer": {"value": 1}})
    assert bad.json()["error"]["code"] == "not_current_item"
    assert me.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "NOPE"}).status_code == 404
    assert me.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1", "kind": "exam"}).status_code == 422
    assert me.get(f"{API}/diagnostic", params={"offering_id": str(o.id), "node": "W3.1"}).status_code == 200
    assert as_user("x@b.example.org").get(f"{API}/diagnostic", params={"offering_id": str(o.id), "node": "W3.1"}).status_code == 404

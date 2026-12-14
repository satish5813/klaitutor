"""Step 18 · adaptive classroom: hints, method suggestions, manual help, feedback, controlled tests, boundaries."""
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.models import Attempt, Decision, Item, KnowledgeState
from tests.conftest import as_user
from tests.test_16_diagnostics import world

API = "/api/v1"


def practise(cl, o, node="W3.1", **kw):
    return cl.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": node, "kind": "practice", **kw})


def test_wrong_practice_answer_gets_a_hint_not_the_answer(db):
    o, _, _ = world(db)
    cl = as_user("a@a.example.org")
    a = practise(cl, o).json()
    q = a["question"]
    assert q["external_id"] == "Q-W3.1-1" and a["progress"]["max"] is None
    r = cl.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q["id"], "answer": {"value": "2"}}).json()
    fb = r["feedback"]
    assert fb["correct"] is False and fb["hint"] == "Every customer appears at least once in a LEFT JOIN." and "solution" not in fb
    assert r["question"]["id"] == q["id"]  # same question again, attempt preserved
    assert "3" not in fb["hint"] and "answer" not in str(r["question"]["stem"])
    ok = cl.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q["id"], "answer": {"value": "3"}}).json()
    assert ok["feedback"]["correct"] is True and ok["feedback"]["solution"] and ok["question"]["id"] != q["id"]


def test_repeated_error_suggests_row_simulation_then_not_repeated(db):
    o, _, _ = world(db)
    cl = as_user("a@a.example.org")
    a = practise(cl, o).json()
    q = a["question"]
    cl.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q["id"], "answer": {"value": "2"}})
    r = cl.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q["id"], "answer": {"value": "2"}}).json()
    s = r["feedback"]["suggest"]
    assert s["primary"]["method"] == "row_simulation" and s["primary"]["duration_min"] == 6 and s["stay"] is True
    assert "INNER JOIN" in s["reason"] and "6 minutes" in s["reason"]
    assert s["primary"]["method"] not in {x["method"] for x in s["alternatives"]}
    cl.post(f"{API}/me/method-feedback", json={"offering_id": str(o.id), "node_id": "W3.1", "method": "row_simulation", "outcome": "opened",
                                               "decision_id": s["decision_id"]})
    h = cl.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()
    assert h["primary"]["method"] not in (None, "row_simulation")  # never the last method used
    third = cl.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q["id"], "answer": {"value": "2"}}).json()
    assert third["feedback"]["moved_on"] is True and third["question"]["id"] != q["id"]


def test_manual_help_works_immediately_and_learns_from_feedback(db):
    o, _, _ = world(db)
    cl = as_user("b@a.example.org")
    n = db.scalar(select(func.count()).select_from(Decision))
    h = cl.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()
    assert h["hold"] is False and h["action"] == "alternative" and h["reason_code"] == "help_requested" and h["primary"]["method"] == "row_simulation"
    assert {q["key"]: q["available"] for q in h["quick"]} == {"simpler": True, "example": True, "telugu": False, "slower": True, "doubt": True, "check": True}
    assert db.scalar(select(func.count()).select_from(Decision)) == n + 1
    for m in ("row_simulation", "trace"):
        cl.post(f"{API}/me/method-feedback", json={"offering_id": str(o.id), "node_id": "W3.1", "method": m, "outcome": "not_helped"})
    cl.post(f"{API}/me/method-feedback", json={"offering_id": str(o.id), "node_id": "W3.1", "method": "case", "outcome": "helped"})
    cl.post(f"{API}/me/method-feedback", json={"offering_id": str(o.id), "node_id": "W3.1", "method": "flashcards", "outcome": "opened"})
    h2 = cl.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()
    assert h2["primary"]["method"] == "case"  # what helped before, not unhelpful ones, not the last one opened


def test_no_method_loop_when_assets_are_missing(db):
    o, _, _ = world(db)
    cl = as_user("a@a.example.org")
    outs = [cl.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W12.2"}).json() for _ in range(3)]
    assert all(x["primary"] is None and x["alternatives"] == [] for x in outs)
    quick = {q["key"]: q for q in outs[0]["quick"]}
    assert not quick["simpler"]["available"] and quick["simpler"]["reason"] and quick["doubt"]["available"] and not quick["check"]["available"]
    f4 = [cl.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "F4"}).json()]
    for _ in range(3):
        m = f4[-1]["primary"]
        if not m:
            break
        cl.post(f"{API}/me/method-feedback", json={"offering_id": str(o.id), "node_id": "F4", "method": m["method"], "outcome": "not_helped"})
        f4.append(cl.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "F4"}).json())
    methods = [x["primary"]["method"] if x["primary"] else None for x in f4]
    assert methods[-1] is None and len([m for m in methods if m]) == len({m for m in methods if m}) == 2  # each once, then stop


def test_controlled_test_has_no_tutoring_interruptions(db):
    o, v, u = world(db)
    now = datetime.now(UTC)
    db.add(Attempt(tenant_id=v.tenant_id, user_id=u["a"].id, offering_id=o.id, version_id=v.id, kind="exam", status="in_progress", started_at=now,
                   updated_at=now, state={}))
    db.commit()
    h = as_user("a@a.example.org").post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()
    assert h["hold"] is True and "primary" not in h
    assert db.scalar(select(func.count()).select_from(Decision)) == 0


def test_practice_readiness_and_boundaries(db):
    o, v, u = world(db)
    db.add(KnowledgeState(tenant_id=v.tenant_id, user_id=u["a"].id, version_id=v.id, node_id="F4", status="support", evidence_count=2))
    db.commit()
    cl = as_user("a@a.example.org")
    r = practise(cl, o).json()
    assert r["error"]["code"] == "prerequisite_gap" and r["error"]["details"] == {"prerequisites": ["F4"]}
    assert practise(cl, o, override=True).status_code == 200  # the learner may choose to practise anyway
    fb = {"offering_id": str(o.id), "node_id": "W3.1"}
    assert cl.post(f"{API}/me/method-feedback", json=fb | {"method": "hypnosis", "outcome": "helped"}).status_code == 422
    assert cl.post(f"{API}/me/method-feedback", json={"offering_id": str(o.id), "node_id": "W3.1", "method": "case", "outcome": "loved"}).status_code == 422
    assert as_user("staff@a.example.org").post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()["error"]["code"] == "learners_only"
    assert as_user("x@b.example.org").post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).status_code == 404
    assert cl.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "NOPE"}).status_code == 404
    assert db.scalar(select(Item).where(Item.external_id == "Q-W3.1-1")).scoring["answer"] == 3

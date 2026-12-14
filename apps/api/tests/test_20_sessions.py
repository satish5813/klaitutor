"""Step 20 · practice sets and tests: stable forms, scoring once, no evidence from memorised repeats, limits, server time."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm.attributes import flag_modified

from app import rules
from app.models import Attempt, Blueprint, Item, Response
from app.routes.sessions import assemble
from tests.conftest import as_user
from tests.test_16_diagnostics import answer, world

API = "/api/v1"


def bp(db, v, ext="SET-F3", **kw) -> Blueprint:
    b = Blueprint(tenant_id=v.tenant_id, version_id=v.id, external_id=ext, title=ext, kind=kw.pop("kind", "micro"),
                  controlled=kw.pop("controlled", False), cells=kw.pop("cells", [{"knowledge_id": "F3", "type": "mcq", "count": 2}]), **kw)
    db.add(b)
    db.commit()
    return b


def seeded(db, v, ext) -> Blueprint:
    return db.scalar(select(Blueprint).where(Blueprint.version_id == v.id, Blueprint.external_id == ext))


def start(cl, o, b):
    return cl.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(b.id)})


def right(db, q) -> dict:
    return {"value": db.get(Item, uuid.UUID(q["id"])).scoring["key"]}


def answer_all(db, cl, s, ok=True):
    for q in s["questions"]:
        a = right(db, q) if ok and q["type"] == "mcq" else {"value": "rows match on keys"} if q["type"] in ("short", "case") else answer(db, q, ok)
        assert cl.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": q["id"], "answer": a, "time_ms": 1000}).status_code == 200


def test_refresh_keeps_items_values_and_answers(db):
    o, v, _ = world(db)
    a = as_user("a@a.example.org")
    s = start(a, o, seeded(db, v, "PRAC-W3.1")).json()
    assert s["kind"] == "set" and len(s["questions"]) == 4 and s["deadline"] is None
    assert all("scoring" not in q and "solution" not in str(q) for q in s["questions"])
    q0 = s["questions"][0]
    a.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": q0["id"], "answer": {"value": "7"}, "explanation": "because", "flagged": True})
    again = a.get(f"{API}/sessions/{s['id']}").json()
    assert [(q["id"], q["stem"]) for q in again["questions"]] == [(q["id"], q["stem"]) for q in s["questions"]]
    assert again["questions"][0]["saved"] == {"value": "7"} and again["questions"][0]["explanation"] == "because" and again["flagged"] == [q0["id"]]
    assert start(a, o, seeded(db, v, "PRAC-W3.1")).json()["id"] == s["id"]  # starting again resumes the same form
    a.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": q0["id"], "answer": {"value": "8"}})
    st = db.get(Attempt, uuid.UUID(s["id"]))
    db.refresh(st)
    rec = st.state["answers"][q0["id"]]
    assert rec["edits"] == 1 and [c["answer"] for c in rec["changes"]] == [{"value": "7"}, {"value": "8"}]


def test_concurrent_submission_scores_once(db):
    o, v, _ = world(db)
    b = bp(db, v)
    a1, a2 = as_user("a@a.example.org"), as_user("a@a.example.org")
    s = start(a1, o, b).json()
    answer_all(db, a1, s)
    with ThreadPoolExecutor(4) as ex:
        outs = list(ex.map(lambda c: c.post(f"{API}/sessions/{s['id']}/submit"), [a1, a2, a1, a2]))
    assert all(r.status_code == 200 for r in outs)
    assert db.scalar(select(func.count()).select_from(Response).where(Response.attempt_id == uuid.UUID(s["id"]))) == 2
    assert {r.json()["result"]["marks"] for r in outs} == {2}
    assert a1.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": s["questions"][0]["id"], "answer": {"value": [0]}}).json()["error"]["code"] \
        == "session_closed"


def test_memorised_repeat_is_not_new_evidence_and_difficulty_steps(db):
    o, v, u = world(db)
    b = bp(db, v)
    a = as_user("a@a.example.org")
    first = start(a, o, b).json()
    answer_all(db, a, first)
    r1 = a.post(f"{API}/sessions/{first['id']}/submit").json()["result"]
    assert r1["percent"] == 100 and r1["repeats"] == 0 and r1["items"][0]["solution"] is not None  # practice shows worked solutions
    inp, _ = rules.gather(db, u["a"].id, v.id, "F3", now=datetime.now(UTC))
    assert len(inp["evidence"]) == 2
    second = start(a, o, b).json()  # the pool has only two MCQs: the same form comes back
    assert {q["id"] for q in second["questions"]} == {q["id"] for q in first["questions"]}
    assert db.get(Attempt, uuid.UUID(second["id"])).state["band"] == 3  # 100 % → one step harder next time
    answer_all(db, a, second)
    r2 = a.post(f"{API}/sessions/{second['id']}/submit").json()["result"]
    assert r2["repeats"] == 2 and r2["marks"] == 2  # still scored for the learner…
    inp, _ = rules.gather(db, u["a"].id, v.id, "F3", now=datetime.now(UTC))
    assert len(inp["evidence"]) == 2  # …but no new independent evidence


def test_selection_without_replacement_and_parallel_forms(db):
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    b = seeded(db, v, "PRAC-W3.1")
    pool = 8
    seen: list[set] = []
    for _ in range(3):
        s = start(a, o, b).json()
        seen.append({q["id"] for q in s["questions"]})
        a.post(f"{API}/sessions/{s['id']}/submit")
    assert not seen[0] & seen[1] and len(seen[0] | seen[1]) == pool  # no repeats until the pool is used up
    assert seen[2] <= seen[0] | seen[1]  # then the least recently used come back
    forms = {tuple((f["item_id"], str(f["params"])) for f in assemble(db, b, u["b"].id, v.id, f"seed{i}", 2)) for i in range(8)}
    assert len(forms) > 1  # different seeds → parallel forms


def test_final_limits_differ_from_unlimited_practice(db):
    o, v, _ = world(db)
    a = as_user("a@a.example.org")
    p = bp(db, v)
    for _ in range(4):
        s = start(a, o, p).json()
        assert a.post(f"{API}/sessions/{s['id']}/submit").status_code == 200
    exam = seeded(db, v, "MOD-2")
    s = start(a, o, exam).json()
    assert s["kind"] == "exam" and s["remaining_s"] > 29 * 60 and all(q["marks"] for q in s["questions"])
    a.post(f"{API}/sessions/{s['id']}/submit")
    r = start(a, o, exam).json()
    assert r["error"]["code"] == "attempts_exhausted"
    lst = {x["title"]: x for x in a.get(f"{API}/offerings/{o.id}/assessments").json()["items"]}
    assert lst["Module 2 test (demo)"]["max_attempts"] == 1 and lst["Module 2 test (demo)"]["awaiting_release"] is True
    assert lst["SET-F3"]["max_attempts"] is None and lst["SET-F3"]["used"] == 4 and lst["SET-F3"]["last"] is not None


def test_controlled_test_hides_help_and_results_until_release(db):
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    exam = seeded(db, v, "MOD-2")
    s = start(a, o, exam).json()
    q = s["questions"][0]
    assert a.post(f"{API}/sessions/{s['id']}/events", json={"type": "hint", "item_id": q["id"]}).json()["error"]["code"] == "no_hints_in_tests"
    assert a.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()["hold"] is True
    assert start(a, o, bp(db, v, "MOD-X", controlled=True, max_attempts=1)).json()["error"]["code"] == "exam_open"
    a.post(f"{API}/sessions/{s['id']}/events", json={"type": "blur"})
    a.post(f"{API}/sessions/{s['id']}/events", json={"type": "focus", "active_ms": 5000})
    answer_all(db, a, s)
    done = a.post(f"{API}/sessions/{s['id']}/submit").json()
    assert done["result"]["released"] is False and "marks" not in done["result"] and "solution" not in str(done)
    assert a.post(f"{API}/attempts/{s['id']}/evaluate").json()["nodes"][0]["action"] == "hold"
    assert a.post(f"{API}/faculty/offerings/{o.id}/tests/{exam.id}/release").status_code == 404
    co = as_user("staff@a.example.org")
    assert co.get(f"{API}/faculty/offerings/{o.id}/tests").json()[0]["submitted"] == 1
    assert co.post(f"{API}/faculty/offerings/{o.id}/tests/{exam.id}/release").json() == {"released": 1}
    assert co.post(f"{API}/faculty/offerings/{o.id}/tests/{exam.id}/release").json() == {"released": 0}  # idempotent
    after = a.get(f"{API}/sessions/{s['id']}").json()["result"]
    assert after["total"] == 5 and after["track"]["breaks"] == 1 and after["track"]["active_ms"] == 5000
    assert after["evaluation"]["academic"]["total"] == 5 and after["evaluation"]["nodes"][0]["action"] != "hold"


def test_server_time_and_accommodations(db):
    o, v, u = world(db)
    co = as_user("staff@a.example.org")
    r = co.put(f"{API}/faculty/offerings/{o.id}/learners/{u['a'].id}/accommodations", json={"extra_time_pct": 50, "note": "approved"})
    assert r.json()["extra_time_pct"] == 50
    a = as_user("a@a.example.org")
    s = start(a, o, seeded(db, v, "MOD-2")).json()
    assert 44 * 60 < s["remaining_s"] <= 45 * 60 and s["accommodations"]["extra_time_pct"] == 50
    at = db.get(Attempt, uuid.UUID(s["id"]))
    q = s["questions"][0]
    a.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": q["id"], "answer": {"value": "saved before time"}})
    db.refresh(at)
    at.state = {**at.state, "deadline": (datetime.now(UTC) - timedelta(minutes=5)).isoformat()}
    flag_modified(at, "state")
    db.commit()
    late = a.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": q["id"], "answer": {"value": "1"}}).json()
    assert late["error"]["code"] == "time_up"
    view = a.get(f"{API}/sessions/{s['id']}").json()
    assert view["status"] == "finished" and view["auto_submitted"] is True
    assert db.scalar(select(func.count()).select_from(Response).where(Response.attempt_id == at.id)) == 1  # the saved answer, not the late one


def test_session_boundaries(db):
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    s = start(a, o, bp(db, v)).json()
    assert as_user("b@a.example.org").get(f"{API}/sessions/{s['id']}").status_code == 404
    assert as_user("x@b.example.org").get(f"{API}/sessions/{s['id']}").status_code == 404
    assert as_user("b@a.example.org").post(f"{API}/sessions/{s['id']}/submit").status_code == 404
    assert start(as_user("staff@a.example.org"), o, bp(db, v, "SET-2")).json()["error"]["code"] == "learners_only"
    assert a.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": str(uuid.uuid4()), "answer": {"value": 1}}).json()["error"]["code"] == "not_in_form"
    assert start(a, o, seeded(db, v, "DIAG-SQL")).status_code == 404
    assert a.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(uuid.uuid4())}).status_code == 404
    assert a.get(f"{API}/faculty/offerings/{o.id}/tests").status_code == 404
    assert a.put(f"{API}/faculty/offerings/{o.id}/learners/{u['a'].id}/accommodations", json={"extra_time_pct": 100}).status_code == 404
    assert a.post(f"{API}/sessions/{s['id']}/events", json={"type": "teleport"}).status_code == 422
    empty = bp(db, v, "EMPTY", cells=[{"knowledge_id": "F3", "type": "coding", "count": 1}])
    assert start(a, o, empty).json()["error"]["code"] == "no_items"

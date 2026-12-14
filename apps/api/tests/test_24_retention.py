"""Step 24 · retention: spaced recall ladder, fake-clock reminder job, overdue handling, reopening one node, marks untouched,
learning gain."""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app import retention
from app.models import Attempt, Item, KnowledgeState, Reminder, Response, ReviewSchedule
from tests.conftest import as_user
from tests.test_16_diagnostics import answer, world
from tests.test_17_rules import attempt, bp, item

API = "/api/v1"


def verified(db):
    """F5 verified from strong evidence inside a failed official test (20%); F6 needs support."""
    o, v, u = world(db)
    strong = [item(db, v, "S1", "F5", "application"), item(db, v, "S2", "F5", "application", ctx="bank", tr=True),
              item(db, v, "S3", "F5", "conceptual"), item(db, v, "S4", "F5", "higher_reasoning"), item(db, v, "S5", "F5", "explanation")]
    weak = [item(db, v, f"W{i}", "F6", "application", marks=4) for i in range(5)]
    for k in range(3):  # unseen recall candidates
        item(db, v, f"R{k}", "F5", "application", ctx="clinic")
    exam = attempt(db, u["a"], o, v, [(x, True) for x in strong] + [(x, False) for x in weak], bp=bp(db, v, 25))
    cl = as_user("a@a.example.org")
    r = cl.post(f"{API}/attempts/{exam.id}/evaluate").json()
    assert r["academic"]["percent"] == 20
    return o, v, u, cl, exam


def sched(db, u, node="F5"):
    db.expire_all()
    return db.scalar(select(ReviewSchedule).where(ReviewSchedule.user_id == u["a"].id, ReviewSchedule.node_id == node))


def make_due(db, s, days_ago=0):
    """Time passes: the schedule and the concept's mirrored review date move together, as the rule engine keeps them."""
    s.due_at = datetime.now(UTC) - timedelta(days=days_ago, minutes=1)
    st = db.scalar(select(KnowledgeState).where(KnowledgeState.user_id == s.user_id, KnowledgeState.node_id == s.node_id))
    st.revision_due_at = s.due_at
    db.commit()


def due_q(cl, o):
    d = cl.get(f"{API}/me/due", params={"offering_id": str(o.id)}).json()
    return d, (d["due"][0] if d["due"] else None)


def test_verified_concept_is_scheduled_and_duplicate_job_runs_make_one_reminder(db):
    o, v, u, cl, _ = verified(db)
    s = sched(db, u)
    assert s and s.stage == 0 and db.scalar(select(func.count()).select_from(ReviewSchedule)) == 1  # F6 (support) is not scheduled
    created = s.created_at
    assert s.due_at == retention.local_due(created, 1)  # start of the learner's next local day
    st = db.scalar(select(KnowledgeState).where(KnowledgeState.user_id == u["a"].id, KnowledgeState.node_id == "F5"))
    assert st.revision_due_at == s.due_at
    clock = s.due_at - timedelta(minutes=1)  # fake clock
    assert retention.remind(db, clock) == 0
    clock = s.due_at + timedelta(hours=2)
    assert retention.remind(db, clock) == 1
    assert retention.remind(db, clock) == 0 and retention.remind(db, clock + timedelta(hours=1)) == 0  # duplicate worker runs
    assert db.scalar(select(func.count()).select_from(Reminder)) == 1
    d, _ = due_q(cl, o)
    assert d["due"] == [] and d["upcoming"][0]["node"] == "F5" and d["intervals"] == [1, 3, 7, 14, 30, 60, 90] and d["timezone"] == "Asia/Kolkata"


def test_missed_review_is_overdue_never_zero(db):
    o, v, u, cl, _ = verified(db)
    s = sched(db, u)
    make_due(db, s, days_ago=3)
    n = db.scalar(select(func.count()).select_from(Response))
    retention.remind(db)
    d, q = due_q(cl, o)
    assert q["overdue_days"] >= 3 and q["question"]["id"] and "never marked as zero" in d["note"] and d["reminders"] == 1
    assert db.scalar(select(func.count()).select_from(Response)) == n  # missing a review creates no failed evidence
    assert due_q(cl, o)[1]["question"]["id"] == q["question"]["id"]  # same question until answered
    nodes = {x["id"]: x for x in cl.get(f"{API}/offerings/{o.id}/my-map").json()["nodes"]}
    assert nodes["F5"]["status"] == "revision" and nodes["F5"]["action"]["kind"] == "review"  # surfaced on the map
    assert "F5" in cl.get(f"{API}/me/plan", params={"offering_id": str(o.id)}).json()["due"]


def test_recall_ladder_reopens_only_that_node_and_keeps_official_marks(db):
    o, v, u, cl, exam = verified(db)
    before = {k: x.status for k, x in ((x.node_id, x) for x in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == u["a"].id)))}
    s = sched(db, u)
    make_due(db, s)
    _, q = due_q(cl, o)
    assert db.get(Item, uuid.UUID(q["question"]["id"])).external_id.startswith("R")  # an unseen question is preferred
    r = cl.post(f"{API}/review/{q['id']}/complete", json={"answer": answer(db, q["question"], True)}).json()
    assert r["correct"] and not r["hinted"] and r["stage"] == 1 and r["interval_days"] == 3 and "further away" in r["message"]
    assert datetime.fromisoformat(r["next_due_at"]) == retention.local_due(datetime.now(UTC), 3)
    assert cl.post(f"{API}/review/{q['id']}/complete", json={"answer": {"value": [0]}}).json()["error"]["code"] == "not_due"
    make_due(db, sched(db, u))
    _, q = due_q(cl, o)
    assert cl.post(f"{API}/review/{q['id']}/hint").json()["hints_used"] == 1
    r = cl.post(f"{API}/review/{q['id']}/complete", json={"answer": answer(db, q["question"], True)}).json()
    assert r["correct"] and r["hinted"] and r["stage"] == 1  # hinted recall keeps the interval
    s = sched(db, u)
    s.stage = 3
    make_due(db, s)
    _, q = due_q(cl, o)
    r = cl.post(f"{API}/review/{q['id']}/complete", json={"answer": answer(db, q["question"], False)}).json()
    assert not r["correct"] and r["stage"] == 1 and r["next"]["reason"] == "recall_failed" and "marks do not change" in r["message"]
    db.expire_all()
    after = {x.node_id: x.status for x in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == u["a"].id))}
    assert after == before | {"F5": "revision"}  # only the recalled concept is reopened
    again = cl.post(f"{API}/attempts/{exam.id}/evaluate").json()
    assert again["academic"]["percent"] == 20 and again["academic"]["result"] == "fail"  # official marks unchanged
    assert db.get(Attempt, exam.id).kind == "practice" and {a.kind for a in db.scalars(select(Attempt).where(Attempt.user_id == u["a"].id))} == {
        "practice", "review"}


def test_recall_boundaries(db):
    o, v, u, cl, _ = verified(db)
    s = sched(db, u)
    assert cl.post(f"{API}/review/{s.id}/complete", json={"answer": {"value": [0]}}).json()["error"]["code"] == "not_due"
    assert cl.post(f"{API}/review/{s.id}/hint").json()["error"]["code"] == "not_due"
    make_due(db, s)
    due_q(cl, o)
    assert as_user("b@a.example.org").post(f"{API}/review/{s.id}/complete", json={"answer": {"value": [0]}}).status_code == 404
    assert as_user("x@b.example.org").post(f"{API}/review/{s.id}/hint").status_code == 404
    assert as_user("x@b.example.org").get(f"{API}/me/due", params={"offering_id": str(o.id)}).status_code == 404
    assert cl.post(f"{API}/review/{uuid.uuid4()}/complete", json={"answer": {}}).status_code == 404
    assert cl.post(f"{API}/review/{s.id}/complete", json={"answer": {"value": "x" * 5000}}).json()["error"]["code"] == "answer_too_long"
    assert as_user("b@a.example.org").get(f"{API}/me/due", params={"offering_id": str(o.id)}).json()["due"] == []


def test_learning_gain_uses_comparable_questions(db):
    o, v, u, cl, _ = verified(db)
    p1, p2 = item(db, v, "G1", "F7", "application"), item(db, v, "G2", "F7", "application", ctx="hospital", tr=True)
    attempt(db, u["a"], o, v, [(p1, False)])
    late = attempt(db, u["a"], o, v, [(p2, True)])
    for r in db.scalars(select(Response).where(Response.attempt_id == late.id)):
        r.created_at += timedelta(hours=1)
    db.commit()
    g = {n["node"]: n for n in cl.get(f"{API}/me/learning-gain", params={"offering_id": str(o.id)}).json()["nodes"]}
    assert g["F7"]["comparable_pairs"] == 1 and g["F7"]["gain_points"] == 100 and g["F7"]["post_unaided"] == 1
    assert g["F7"]["new_context"] == {"answered": 1, "correct": 1}
    assert g["F6"]["gain_points"] is None or g["F6"]["comparable_pairs"] >= 0

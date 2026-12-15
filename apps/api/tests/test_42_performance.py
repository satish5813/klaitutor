"""Student performance for staff: practice funnel, weak/strong topics, recoveries and prerequisites to revise (perf-v1)."""
from sqlalchemy import select

from app import performance
from app.models import Offering, Tenant
from tests import factory as f
from tests.conftest import as_user
from tests.test_40_practice_pyramid import _run

API = "/api/v1"


def _r(learner, attempt, node, stage, correct, item=None, needs=()):
    return {"learner": learner, "attempt": attempt, "node": node, "stage": stage, "correct": correct, "item": item or f"{attempt}{stage}{correct}",
            "needs": list(needs)}


def test_attempt_result_walks_the_pyramid():
    assert performance.attempt_result([("easy", True), ("easy", True), ("medium", False), ("medium", False)]) == {"passed": 1, "stopped_at": "medium"}
    assert performance.attempt_result([("easy", True), ("medium", True), ("hard", True)]) == {"passed": 3, "stopped_at": None}
    assert performance.attempt_result([("easy", False), ("easy", False), ("easy", True)]) == {"passed": 0, "stopped_at": "easy"}
    assert performance.attempt_result([("easy", None)]) == {"passed": 0, "stopped_at": None}  # a written answer awaiting marking


def test_groups_recovery_and_gaps():
    names = {"T1": "Joins", "T2": "Ratios", "T3": "KPIs", "P": "Keys"}
    rows = [
        # Asha: stops at Easy on T1 and T3, at Medium on T2 (prerequisite P missed twice) -> needs support
        _r("a", 1, "T1", "easy", False), _r("a", 1, "T1", "easy", False),
        _r("a", 2, "T2", "easy", True), _r("a", 2, "T2", "medium", False, needs=["P"]), _r("a", 2, "T2", "medium", False, item="x", needs=["P"]),
        _r("a", 3, "T3", "easy", False),
        # Ravi: stopped at medium on T1, came back and passed all -> recovered; T2 passed all -> strong
        _r("r", 4, "T1", "easy", True), _r("r", 4, "T1", "medium", False, needs=["P"]),
        _r("r", 5, "T1", "easy", True, item="e2"), _r("r", 5, "T1", "medium", True, item="m2"), _r("r", 5, "T1", "hard", True, item="h2"),
        _r("r", 6, "T2", "easy", True), _r("r", 6, "T2", "medium", True), _r("r", 6, "T2", "hard", True),
    ]
    out = performance.build({"a": "Asha", "r": "Ravi", "n": "Nila"}, rows, names)
    by = {x["name"]: x for x in out["learners"]}
    assert by["Asha"]["group"] == "needs_support" and set(by["Asha"]["weak"]) == {"Joins", "Ratios", "KPIs"}
    assert by["Asha"]["revise_first"] == [{"node": "P", "name": "Keys", "missed": 2}]
    assert by["Ravi"]["group"] == "strong" and by["Ravi"]["recovered"] == ["Joins"] and by["Ravi"]["funnel"] == {"easy": 2, "medium": 2, "hard": 2}
    assert by["Nila"]["group"] == "not_started" and out["learners"][0]["name"] == "Asha"
    assert {g["group"]: g["count"] for g in out["groups"]} == {"needs_support": 1, "strong": 1, "on_track": 0, "not_started": 1}
    t1 = next(t for t in out["topics"] if t["node"] == "T1")
    assert (t1["easy"], t1["passed_all"], t1["learners"]) == (1, 1, 2)


def test_performance_endpoint_staff_only(db):
    _run(db, {"E1": 0, "E2": 0, "M1": 1, "M2": 1, "H1": 0})
    o = db.scalar(select(Offering))
    f.user(db, db.get(Tenant, o.tenant_id), "fac@a.example.org", "admin")
    db.commit()
    fac = as_user("fac@a.example.org")
    r = fac.get(f"{API}/faculty/cohorts/{o.id}/performance")
    assert r.status_code == 200, r.text
    me = next(x for x in r.json()["learners"] if x["topics_practised"])
    assert me["topics"][0]["stopped_at"] == "medium" and me["funnel"] == {"easy": 1, "medium": 0, "hard": 0} and me["revise_first"]
    assert as_user("stu@a.example.org").get(f"{API}/faculty/cohorts/{o.id}/performance").status_code == 404


def test_by_co_verdicts_and_signals():
    topics = [{"node": "T1", "learners": 3, "weak": 0, "developing": 1, "strong": 2, "past_medium": 2},
              {"node": "T2", "learners": 3, "weak": 2, "developing": 1, "strong": 0, "past_medium": 0},
              {"node": "T3", "learners": 1, "weak": 1, "developing": 0, "strong": 0, "past_medium": 0}]
    course = [{"node": "T1", "name": "A", "co": "CO1"}, {"node": "T2", "name": "B", "co": "CO1"}, {"node": "T3", "name": "C", "co": "CO2"},
              {"node": "T4", "name": "D", "co": "CO2"}]
    out = performance.by_co(topics, course, 5, {"T2": {"help": 2, "doubts": 1, "not_helped": 0}})
    co1, co2 = out
    assert [t["verdict"] for t in co1["topics"]] == ["understood", "attention"] and co1["weak"] == 2 and co1["topics"][1]["signals"]["help"] == 2
    assert [t["verdict"] for t in co2["topics"]] == ["too_few", "too_few"] and co2["topics"][1]["not_practised"] == 5

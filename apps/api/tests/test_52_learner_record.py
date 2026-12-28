"""A learner's own record: topic by topic, retakes and why, and the short teaching note the tutor model gets. Private, rules only."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app import learner
from app.models import Attempt, User
from tests.conftest import as_user
from tests.test_12_alternatives import world

API = "/api/v1"


def _attempt(db, u, o, v, n, minutes, reason=None):
    t = datetime.now(UTC) - timedelta(minutes=minutes)
    a = Attempt(tenant_id=o.tenant_id, user_id=u.id, offering_id=o.id, version_id=v.id, kind="ladder", target_node="W3.1", status="finished",
                started_at=t, updated_at=t, finished_at=t, state={})
    db.add(a)
    db.flush()
    if n > 1:
        a.state = {"retake": learner.retake_info(db, u.id, a, reason)}
    return a


def test_retakes_are_counted_with_the_reason_and_stay_private(db):
    o, v = world(db)
    u = db.scalar(select(User).where(User.email == "stu@a.example.org"))
    first = _attempt(db, u, o, v, 1, 60)
    assert first.state == {}  # a first attempt is not a retake
    second = _attempt(db, u, o, v, 2, 30, reason="slipped")
    assert second.state["retake"]["n"] == 2 and second.state["retake"]["reason"] == "slipped"
    assert learner.retake_info(db, u.id, _attempt(db, u, o, v, 3, 5), "nonsense")["reason"] == "not_given"  # only listed reasons are kept
    db.commit()
    stu, other = as_user("stu@a.example.org"), as_user("stu2@a.example.org")
    r = stu.get(f"{API}/me/learning-record", params={"offering_id": str(o.id)}).json()
    topic = next(t for m in r["modules"] for t in m["topics"] if t["node"] == "W3.1")
    assert topic["attempts"] == 3 and len(topic["retakes"]) == 2 and r["totals"]["retakes"] == 2
    assert [x["reason"] for x in topic["retakes"]] == ["slipped", "not_given"]
    # the learner can correct the reason; a first attempt or an unknown reason is refused
    assert stu.put(f"{API}/attempts/{topic['retakes'][1]['attempt_id']}/retake-reason", json={"reason": "time"}).status_code == 200
    assert stu.put(f"{API}/attempts/{topic['retakes'][1]['attempt_id']}/retake-reason", json={"reason": "bogus"}).status_code == 422
    assert stu.put(f"{API}/attempts/{first.id}/retake-reason", json={"reason": "time"}).status_code == 422
    assert other.put(f"{API}/attempts/{second.id}/retake-reason", json={"reason": "time"}).status_code in (403, 404)  # someone else's attempt
    mods = stu.get(f"{API}/me/learning-record", params={"offering_id": str(o.id)}).json()["modules"]
    again = next(t for m in mods for t in m["topics"] if t["node"] == "W3.1")
    assert again["retakes"][1]["reason"] == "time"
    # another learner sees none of it
    mine = other.get(f"{API}/me/learning-record", params={"offering_id": str(o.id)}).json()
    assert mine["totals"]["retakes"] == 0


def test_the_tutor_note_reflects_the_record_and_is_empty_for_a_new_learner(db):
    o, v = world(db)
    u = db.scalar(select(User).where(User.email == "stu@a.example.org"))
    new = db.scalar(select(User).where(User.email == "stu2@a.example.org"))
    assert learner.tutor_note(db, u.id, v.id, "W3.1") == ""
    _attempt(db, u, o, v, 1, 60)
    _attempt(db, u, o, v, 2, 30, reason="not_understood")
    db.commit()
    note = learner.tutor_note(db, u.id, v.id, "W3.1")
    assert "retaken the topic exam 1 time" in note and "did not understand" in note and "from the basics" in note
    assert learner.tutor_note(db, new.id, v.id, "W3.1") == ""  # nothing leaks between learners
    assert learner.traits(db, u.id)["retake_reasons"] == {"not_understood": 1}


def test_personal_model_is_off_unless_the_server_switch_is_on_and_forgets_on_withdrawal(db, monkeypatch):
    from app import personal
    from app.config import settings
    from app.models import PersonalExample
    o, v = world(db)
    u = db.scalar(select(User).where(User.email == "stu@a.example.org"))
    stu = as_user("stu@a.example.org")
    got = {"ok": True, "answer": "A join matches rows.", "citations": ["S1"]}

    class P:  # what the chat route passes
        id, tenant_id = u.id, u.tenant_id
    assert stu.get(f"{API}/me/personal-model").json() == {"enabled": False, "consent": False, "status": "collecting", "examples": 0}
    assert stu.put(f"{API}/me/personal-model", json={"consent": True}).json()["error"]["code"] == "not_enabled"  # the switch is off by default
    personal.keep(db, P, v.id, "W3.1", "what is a join", got, "note")
    assert db.scalar(select(PersonalExample)) is None
    monkeypatch.setattr(settings, "personal_models", True)
    personal.keep(db, P, v.id, "W3.1", "what is a join", got, "note")  # switch on, but the learner has not agreed
    assert db.scalar(select(PersonalExample)) is None
    assert stu.put(f"{API}/me/personal-model", json={"consent": True}).json()["consent"] is True
    personal.keep(db, P, v.id, "W3.1", "what is a join", got, "note")
    personal.keep(db, P, v.id, "W3.1", "again", {**got, "verbatim": True}, "note")  # the notes' own words are not a model answer: not kept
    db.commit()
    assert stu.get(f"{API}/me/personal-model").json()["examples"] == 1
    assert stu.put(f"{API}/me/personal-model", json={"consent": False}).json()["examples"] == 0  # withdrawing deletes what was kept

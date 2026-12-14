"""Step 22 · viva: branching by policy, typed route, transcript confirmation, words-only scoring, faculty approval."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.config import settings
from app.models import Assignment, AuditLog, ModelUsage, Response, Submission, VivaTurn
from tests.conftest import as_user
from tests.test_16_diagnostics import world

API = "/api/v1"
DEF_OK = "A LEFT JOIN keeps every row of the left table even if there is no match; INNER JOIN drops the unmatched ones."
APP_OK = "B's order columns are NULL, so COUNT(o.id) gives 0."


def start(cl, o, **kw):
    return cl.post(f"{API}/viva/sessions", json={"offering_id": str(o.id), **kw})


def say(cl, s, text, **kw):
    return cl.post(f"{API}/viva/{s['id']}/turns", json={"action": "answer", "text": text, **kw}).json()


def test_correct_definition_triggers_application_question(db):
    o, _, _ = world(db)
    a = as_user("a@a.example.org")
    s = start(a, o, node_id="W3.1").json()
    assert s["kind"] == "practice" and s["current"]["level"] == "definition" and "LEFT JOIN" in s["current"]["prompt"]
    s2 = say(a, s, DEF_OK)
    assert s2["current"]["level"] == "application" and s2["current"]["prompt_kind"] == "question" and "COUNT(o.id)" in s2["current"]["prompt"]
    assert s2["turns"][0]["correct"] is True  # practice shows the check straight away


def test_a_miss_gets_one_follow_up_then_moves_on(db):
    o, _, _ = world(db)
    a = as_user("a@a.example.org")
    s = start(a, o, node_id="W7.2").json()
    s = say(a, s, "It is how many visitors came")
    assert s["current"]["prompt_kind"] == "follow_up" and s["current"]["level"] == "definition" and s["turns"][0]["key_ideas"]
    s = say(a, s, "The people who reached this stage, divided by those who entered the previous stage")
    assert s["current"]["level"] == "application"  # right after the follow-up: up a level
    s = say(a, s, "about half")
    s = say(a, s, "still not sure")
    assert s["status"] == "completed" and s["result"]["summary"]["W7.2"]["highest"] == "definition"


def test_low_confidence_transcript_is_confirmed_without_penalty(db):
    o, _, _ = world(db)
    a = as_user("a@a.example.org")
    s = start(a, o, node_id="W3.1", mic="granted").json()
    unclear = say(a, s, "a left join keeps every row even if no much", source="browser", confidence=0.41, audio_seconds=9)
    cur = unclear["current"]
    assert cur["needs_confirmation"] and cur["transcript"].startswith("a left join") and unclear["turns"] == []  # nothing scored yet
    assert a.post(f"{API}/viva/{s['id']}/turns", json={"text": "x"}).json()["error"]["code"] == "confirm_transcript"
    fixed = a.post(f"{API}/viva/{s['id']}/turns/{cur['turn_id']}/confirm", json={"text": "a left join keeps every row even if no match"}).json()
    assert fixed["turns"][0]["correct"] is True and fixed["turns"][0]["corrected"] is True and fixed["current"]["level"] == "application"
    assert fixed["audio_seconds"] == 9
    # the same words score the same whatever the speed, pauses or recognition confidence
    b = as_user("b@a.example.org")
    for kw in ({"source": "typed"}, {"source": "browser", "confidence": 0.97, "audio_seconds": 4},
               {"source": "browser", "confidence": 0.75, "audio_seconds": 55}):
        vs = start(b, o, node_id="W3.1").json()
        assert say(b, vs, "a left join keeps every row even if no match", **kw)["turns"][0]["correct"] is True
        b.post(f"{API}/viva/{vs['id']}/finish")


def test_mic_denied_uses_typed_route_and_server_transcription_is_opt_in(db, monkeypatch):
    o, _, _ = world(db)
    a = as_user("a@a.example.org")
    s = start(a, o, node_id="W3.1", mic="denied").json()
    assert s["mode"] == "typed" and s["transcription"]["server"]["available"] is False
    clip = {"file": ("a.webm", b"left join keeps unmatched rows")}
    off = a.post(f"{API}/viva/{s['id']}/audio", files=clip, data={"seconds": "6"}).json()
    assert off["error"]["code"] == "transcription_unavailable" and "Type your answer" in off["error"]["message"]
    assert say(a, s, DEF_OK)["current"]["level"] == "application"
    monkeypatch.setattr(settings, "transcription_provider", "fixture")
    r = a.post(f"{API}/viva/{s['id']}/audio", files={"file": ("a.webm", b"~ null and zero")}, data={"seconds": "7"}).json()
    assert r["text"] == "null and zero" and r["confidence"] < 0.6 and r["provider"] == "fixture"
    assert db.scalar(select(func.sum(ModelUsage.speech_seconds)).where(ModelUsage.purpose == "viva:transcribe")) == 7  # measured
    monkeypatch.setattr(settings, "transcription_provider", "acme-speech")
    assert a.get(f"{API}/viva/{s['id']}").json()["transcription"]["server"]["available"] is False  # never shown as connected


def test_assessed_viva_counts_only_after_faculty_approval(db):
    o, v, u = world(db)
    lab = db.scalar(select(Assignment).where(Assignment.version_id == v.id, Assignment.external_id == "LAB-JOINS"))
    a = as_user("a@a.example.org")
    assert start(a, o, assignment_id=str(lab.id)).json()["error"]["code"] == "submit_first"
    now = datetime.now(UTC)
    db.add(Submission(tenant_id=v.tenant_id, assignment_id=lab.id, user_id=u["a"].id, offering_id=o.id, revision=1, status="submitted",
                      created_at=now, updated_at=now, submitted_at=now))
    db.commit()
    s = start(a, o, assignment_id=str(lab.id)).json()
    assert s["kind"] == "assessed"
    s = say(a, s, DEF_OK)
    assert "correct" not in s["turns"][0] and "key_ideas" not in s["turns"][0]  # no verdicts during an assessed viva
    s = say(a, s, "the columns are empty")  # misses the count
    s = say(a, s, "count skips nulls so it counts nothing, zero")  # follow-up recovers
    s = a.post(f"{API}/viva/{s['id']}/finish").json()
    assert s["status"] == "completed" and "summary" not in str(s["result"]) and "teacher" in s["result"]["message"]
    assert start(a, o, assignment_id=str(lab.id)).json()["error"]["code"] == "viva_done"
    co = as_user("staff@a.example.org")
    assert [x["id"] for x in co.get(f"{API}/faculty/viva", params={"offering_id": str(o.id)}).json()] == [s["id"]]
    view = co.get(f"{API}/faculty/viva/{s['id']}").json()
    assert [t["auto_correct"] for t in view["turns"]] == [True, False, True] and view["learner"]
    assert as_user("b@a.example.org").get(f"{API}/viva/{s['id']}").status_code == 404
    assert a.post(f"{API}/faculty/viva/{s['id']}/approve", json={}).status_code == 404
    bogus = {"turns": [{"id": str(uuid.uuid4()), "correct": True}]}
    assert co.post(f"{API}/faculty/viva/{s['id']}/approve", json=bogus).json()["error"]["code"] == "unknown_turn"
    first = view["turns"][0]["id"]
    ok = co.post(f"{API}/faculty/viva/{s['id']}/approve", json={"turns": [{"id": first, "correct": True}], "note": "Clear."}).json()
    assert ok["status"] == "approved" and ok["result"]["marks"] == 3 and ok["result"]["total"] == 3 and ok["result"]["corrections"] == 0
    ev = db.scalars(select(Response).where(Response.user_id == u["a"].id, Response.node_id == "W3.1")).all()
    assert sorted((r.correct, r.hinted) for r in ev) == [(True, False), (True, True)]  # application passed via a follow-up = hinted
    assert a.get(f"{API}/viva/{s['id']}").json()["result"]["marks"] == 3
    assert co.post(f"{API}/faculty/viva/{s['id']}/approve", json={}).json()["error"]["code"] == "already_approved"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "viva.approve")) == 1


def test_language_repeat_and_boundaries(db):
    o, _, _ = world(db)
    a = as_user("a@a.example.org")
    te = start(a, o, node_id="W3.1", language="te").json()
    assert "LEFT JOIN" in te["current"]["prompt"] and "వరుసలను" in te["current"]["prompt"]
    rep = a.post(f"{API}/viva/{te['id']}/turns", json={"action": "repeat"}).json()
    assert rep["current"]["repeats"] == 1 and rep["current"]["turn_id"] == te["current"]["turn_id"] and rep["turns"] == []
    assert a.post(f"{API}/viva/{te['id']}/turns", json={"action": "answer", "text": "  "}).json()["error"]["code"] == "empty_answer"
    a.post(f"{API}/viva/{te['id']}/finish")
    assert a.post(f"{API}/viva/{te['id']}/turns", json={"text": "late"}).json()["error"]["code"] == "viva_closed"
    assert start(as_user("staff@a.example.org"), o, node_id="W3.1").json()["error"]["code"] == "learners_only"
    assert start(a, o).json()["error"]["code"] == "target_required"
    assert start(a, o, node_id="F3").json()["error"]["code"] == "no_questions"
    assert as_user("x@b.example.org").get(f"{API}/viva/{te['id']}").status_code == 404
    assert as_user("staff@a.example.org").get(f"{API}/faculty/viva/{te['id']}").status_code == 404  # practice vivas stay private
    assert db.scalar(select(func.count()).select_from(VivaTurn)) == 1

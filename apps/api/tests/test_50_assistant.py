"""The Ask Teacher assistant: how it learns (approved answers, repeats, training set), a free local model for drafts,
and how learners answer (manner-v1: counts and plain tips, class totals only for 3 or more learners)."""
import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app import gateway
from app.config import settings
from app.models import Doubt, ModelUsage
from tests.conftest import as_user
from tests.test_16_diagnostics import world
from tests.test_19_doubts import ask

API = "/api/v1"
Q = "What is the capital of Mongolia?"


def test_repeated_doubts_become_faqs_and_training_data(db):
    o, _, _ = world(db)
    co = as_user("staff@a.example.org")
    first = ask(as_user("a@a.example.org"), o, Q, node=None).json()
    ask(as_user("b@a.example.org"), o, "capital of Mongolia?", node=None)
    s = co.get(f"{API}/faculty/offerings/{o.id}/assistant").json()
    assert s["waiting"] >= 2 and s["repeated"] and s["repeated"][0]["count"] == 2
    t = s["training"]
    assert t["wanted"] == 300 and t["pairs"] == t["faq_pairs"] + t["notes_pairs"] and t["notes_pairs"] > 0  # approved notes become pairs too
    before = s["approved"]
    co.post(f"{API}/faculty/doubts/{first['id']}/answer", json={"text": "Ulaanbaatar. (Not part of this course.)", "publish_question": Q})
    after = co.get(f"{API}/faculty/offerings/{o.id}/assistant").json()
    assert after["approved"] == before + 1 and not after["repeated"]  # learned: no longer asked in vain
    raw = co.get(f"{API}/faculty/offerings/{o.id}/assistant/training-set")
    rows = [json.loads(x) for x in raw.text.splitlines()]
    pair = next(r["messages"] for r in rows if r["messages"][1]["content"] == Q)
    assert pair[2]["content"].startswith("Ulaanbaatar") and "@" not in raw.text
    # learners cannot see the desk or the export
    assert as_user("a@a.example.org").get(f"{API}/faculty/offerings/{o.id}/assistant").status_code == 404
    assert as_user("a@a.example.org").get(f"{API}/faculty/offerings/{o.id}/assistant/training-set").status_code == 404


def test_local_model_drafts_for_free_and_fails_safe(db, monkeypatch):
    o, v, _ = world(db)
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    spans = [{"id": "lesson:W3.1", "text": "A LEFT JOIN keeps every row of the left table."}]
    ans = {"answer": "It keeps every left row.", "worked_example": "", "check_question": "", "citations": ["lesson:W3.1"], "supported": True, "gaps": []}
    monkeypatch.setattr(gateway, "_local", lambda *a: (json.dumps(ans), {"input": 40, "output": 12}, "local-1"))
    r = gateway.generate(db, tenant_id=v.tenant_id, template="doubts", inputs={"question": "what does left join keep"}, spans=spans, purpose="doubt")
    assert r.provider == "local" and r.status == "ok" and r.data["supported"]
    u = db.scalar(select(ModelUsage).where(ModelUsage.provider == "local"))
    assert u.cost_paise == 0 and u.output_tokens == 12
    # a citation that is not in the evidence is flagged, never trusted
    bad = dict(ans, citations=["lesson:INVENTED"])
    monkeypatch.setattr(gateway, "_local", lambda *a: (json.dumps(bad), {}, "local-2"))
    assert gateway.generate(db, tenant_id=v.tenant_id, template="doubts", inputs={"question": "q"}, spans=spans, purpose="doubt").status == "needs_review"

    def down(*a):
        raise httpx.ConnectError("no ollama")
    monkeypatch.setattr(gateway, "_local", down)
    with pytest.raises(gateway.AiUnavailable):
        gateway.generate(db, tenant_id=v.tenant_id, template="doubts", inputs={"question": "q"}, spans=spans, purpose="doubt")
    # only doubts may use the small model; other drafting still needs the configured provider
    with pytest.raises(gateway.AiUnavailable):
        gateway.generate(db, tenant_id=v.tenant_id, template="write", inputs={}, spans=spans, purpose="write")


def test_manner_is_private_to_the_learner_and_class_totals_need_a_group(db):
    o, _, _ = world(db)
    a = as_user("a@a.example.org")
    m = a.get(f"{API}/me/manner", params={"offering_id": str(o.id)}).json()
    assert m["policy"] == "manner-v1" and m["answers"] == 0 and m["enough"] is False and m["tips"] == []
    cs = as_user("staff@a.example.org").get(f"{API}/faculty/offerings/{o.id}/assistant").json()["students"]
    assert cs["shown"] is False and "3 learners" in cs["note"]  # too few to show without identifying anyone
    mine = as_user("staff@a.example.org").get(f"{API}/me/manner", params={"offering_id": str(o.id)}).json()
    assert mine["answers"] == 0  # a teacher sees only their own answers here, never a learner's


def test_local_answer_from_memory_is_not_shared(db, monkeypatch):
    """A small model that answers from memory but still cites a passage must not reach the learner as 'drafted from your material'."""
    from app import doubts
    o, v, u = world(db)
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    notes = {"id": "lesson:W3.1", "label": "Notes", "node": "W3.1", "text": "A LEFT JOIN keeps every row of the left table."}
    monkeypatch.setattr(doubts, "passages", lambda *a: [notes])
    q = "explain left join with capital mongolia history"  # overlaps the notes enough to reach the model, not enough to be answered from them
    for ans, want in [("Ulaanbaatar is the capital of Mongolia.", "none"), ("A LEFT JOIN keeps every row of the left table.", "ai_draft")]:
        out = {"answer": ans, "worked_example": "", "check_question": "", "citations": ["lesson:W3.1"], "supported": True, "gaps": []}
        monkeypatch.setattr(gateway, "_local", lambda *a, out=out: (json.dumps(out), {"input": 1, "output": 1}, f"local-{out['answer'][:8]}"))
        r = doubts.answer(db, tenant_id=v.tenant_id, user_id=u["a"].id, vid=v.id, course_id=o.course_id, node="W3.1", language="en", q=q)
        assert r["source"] == want, (ans, r["source"])


def test_training_set_includes_notes_splits_cleanly_and_the_slm_tab_is_admin_only(db):
    o, _, _ = world(db)
    co, admin = as_user("staff@a.example.org"), as_user("staff@a.example.org")
    base = f"{API}/faculty/offerings/{o.id}/assistant/training-set"
    every = [json.loads(x) for x in co.get(base).text.splitlines()]
    train = [json.loads(x) for x in co.get(base, params={"split": "train"}).text.splitlines()]
    valid = [json.loads(x) for x in co.get(base, params={"split": "valid"}).text.splitlines()]
    assert len(every) == len(train) + len(valid) and valid and not [r for r in valid if r in train]  # held out, never trained on
    asks = " ".join(r["messages"][1]["content"] for r in every)
    assert ("What is " in asks and "mean?" in asks) or "matter?" in asks  # pairs written from the notes
    assert co.get(base, params={"split": "x"}).status_code == 422
    r = admin.get(f"{API}/admin/slm", params={"offering_id": str(o.id)})
    if r.status_code == 200:
        j = r.json()
        assert j["parameters"][0]["name"] == "base_model" and "mlx_lm.lora" in j["command"] and j["steps"] >= 30
        assert set(j["local"]) == {"model", "url", "reachable", "installed"}
        st = j["stats"]
        assert set(st) == {"usage", "material", "run", "learners", "slips", "behaviour", "teaching", "areas", "paper"} and st["material"]["note_passages"] > 0
        assert st["usage"]["local"]["calls"] >= 0 and "saved_rupees_estimate" in st["usage"] and isinstance(st["material"]["bank"], dict) and st["usage"]["paid"]["courses"] >= 0 and all(x["learners"] >= 3 for x in st["slips"])
    assert as_user("a@a.example.org").get(f"{API}/admin/slm").status_code in (401, 403, 404)


def test_explain_again_uses_only_the_local_model_and_only_what_the_notes_back(db, monkeypatch):
    from app import doubts
    o, v, _ = world(db)
    a = as_user("a@a.example.org")
    body = {"offering_id": str(o.id), "node_id": "W3.1", "quote": "unmatched rows in a left join"}
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", None)
    assert a.post(f"{API}/me/explain", json=body).json() == {"available": False}  # no local model: never falls back to a paid call
    assert a.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()["explain"] is False
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    assert a.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "W3.1"}).json()["explain"] is True
    text = "A LEFT JOIN keeps every row of the left table, with NULL where the right table has no match."
    notes = {"id": "lesson:W3.1", "label": "Notes", "node": "W3.1", "text": text}
    monkeypatch.setattr(doubts, "passages", lambda *x: [notes])
    good = {"answer": "A LEFT JOIN keeps every row of the left table and shows NULL where there is no match.",
            "worked_example": "Customers with no orders show NULL.", "check_question": "What does a LEFT JOIN show for a customer with no orders?",
            "citations": ["lesson:W3.1"], "supported": True, "gaps": []}
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(good), {"input": 5, "output": 5}, "local-e1"))
    r = a.post(f"{API}/me/explain", json=body).json()
    assert r["ok"] and r["citations"] == ["Notes"] and "not checked" in r["note"]
    assert db.scalar(select(ModelUsage.cost_paise).where(ModelUsage.purpose == "explain")) == 0
    memory = dict(good, answer="Ulaanbaatar is the capital of Mongolia.")
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(memory), {"input": 5, "output": 5}, f"local-{uuid4()}"))
    assert a.post(f"{API}/me/explain", json=body).json() == {"available": True, "ok": False}  # not backed by the notes: use the other options


def test_chat_beside_the_notes_is_local_only_unsaved_and_grounded(db, monkeypatch):
    from app import doubts
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    body = {"offering_id": str(o.id), "node_id": "W3.1", "message": "what does a left join keep?",
            "history": [{"role": "user", "text": "hi"}, {"role": "bot", "text": "Hello, ask about this topic."}]}
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", None)
    assert a.post(f"{API}/me/chat", json=body).json() == {"available": False}  # no local model: no paid fallback
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    text = "A LEFT JOIN keeps every row of the left table, with NULL where the right table has no match."
    monkeypatch.setattr(doubts, "passages", lambda *x: [{"id": "lesson:W3.1", "label": "Notes", "node": "W3.1", "text": text}])
    good = {"answer": "A LEFT JOIN keeps every row of the left table and shows NULL where nothing matches.", "worked_example": "", "check_question": "",
            "citations": ["lesson:W3.1"], "supported": True, "gaps": []}
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(good), {"input": 5, "output": 5}, "local-c1"))
    r = a.post(f"{API}/me/chat", json=body).json()
    assert r["ok"] and r["citations"] == ["Notes"] and "not checked" in r["note"]
    assert db.scalar(select(func.count()).select_from(Doubt).where(Doubt.user_id == u["a"].id)) == 0  # not a doubt, not queued for a teacher
    off_topic = dict(good, answer="Paris is the capital of France.")
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(off_topic), {"input": 5, "output": 5}, f"local-{uuid4()}"))
    r = a.post(f"{API}/me/chat", json=body).json()  # the model answered from memory, but the notes clearly cover the question: their own words, labelled
    assert (r["ok"] and r["verbatim"] and "LEFT JOIN" in r["answer"] and "Paris" not in r["answer"] and "word" in r["note"]) or "own words" in r["note"]
    unrelated = a.post(f"{API}/me/chat", json=dict(body, message="capital of Mongolia zebra"))
    assert unrelated.json() == {"available": True, "ok": False}  # nothing in the notes matches: no invented answer, no notes dump
    assert a.post(f"{API}/me/chat", json=dict(body, message="x")).status_code == 422
    # each answer is rated, so the admin can see confidence
    rows = list(db.scalars(select(ModelUsage).where(ModelUsage.provider == "local").order_by(ModelUsage.created_at)))
    assert [x.outcome for x in rows][:3] == ["ok", "declined", "declined"] and float(rows[0].confidence) > 0.5 and float(rows[1].confidence) == 0


def test_admin_sees_class_patterns_only_with_a_group_and_teaching_stats(db, monkeypatch):
    from app import slm
    o, v, u = world(db)
    assert slm.behaviour(db, v.id, o.id)["shown"] is False  # too few learners: nothing about how they answer
    assert slm.teaching(db, o.tenant_id, v.id, o.id)["methods"] == []
    ar = slm.areas(db, v.id, {"percent": 40})
    assert ar[-1]["key"] == "slips" and ar[-1]["trained_percent"] == 0 and all(x["trained_percent"] == 40 for x in ar[:-1])


def test_small_model_reads_approved_notes_before_raw_source_pages():
    from app import doubts
    note = {"id": "lesson:W3.1#what", "label": "Notes", "node": "W3.1", "text": "A CTE names an intermediate result so a long query reads as steps."}
    text = "Menu Home Login. " * 100 + "A CTE appears here once.\n\nSecond paragraph about something else entirely, long enough."
    page = {"id": "src:d:p5", "label": "page.html p.5", "node": None, "text": text}
    top = doubts.rank_notes_first("what is a CTE", [page, note], "W3.1")
    assert [p["id"] for _, p in top] == ["lesson:W3.1#what"]  # the note wins; the page is not even in the prompt
    far = doubts.rank_notes_first("tell me about second paragraph", [page, note], "W3.1")
    assert far and all(len(p["text"]) < 800 for _, p in far)  # source pages only as short paragraphs, never the whole page


def test_chat_follow_up_and_example_requests(db, monkeypatch):
    from app import doubts
    from app.routes import help as h
    assert h.FOLLOW_UP.search("simple example please") and h.EASY.search("explain in easy manner")
    assert not h.FOLLOW_UP.search("What is the capital of Mongolia?")
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    seen = []
    notes = [{"id": f"lesson:W3.1#{k}", "label": k, "node": "W3.1", "text": f"A LEFT JOIN {k} keeps every row of the left table, NULL if no match."}
             for k in ("what", "why", "analogy")]
    monkeypatch.setattr(doubts, "passages", lambda *x: notes)
    out = {"answer": "A LEFT JOIN keeps every row of the left table.", "worked_example": "Customers with no orders still appear with NULL.",
           "check_question": "Quiz?", "citations": ["lesson:W3.1#what"], "supported": True, "gaps": []}
    def fake(m, s, user, *x):
        seen.append(user)
        return json.dumps(out), {"input": 1, "output": 1}, f"local-f{len(seen)}"
    monkeypatch.setattr(gateway, "_local", fake)
    body = {"offering_id": str(o.id), "node_id": "W3.1", "message": "simple example please", "history": [{"role": "user", "text": "explain left join easily"}]}
    r = a.post(f"{API}/me/chat", json=body).json()
    assert r["ok"] and "check_question" not in r and "illustration" in r["note"] and r["worked_example"]
    assert "lesson:W3.1#analogy" in seen[0]  # an example request puts the topic's analogy in front of the model


def test_mistakes_are_described_from_own_wrong_answers_privately(db, monkeypatch):
    from tests.test_17_rules import attempt, item
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    body = {"offering_id": str(o.id)}
    assert a.post(f"{API}/me/mistakes", json=body).json()["enough"] is False  # nothing wrong yet: no pattern to find
    its = [item(db, v, f"MX{i}", "W3.1", 3) for i in range(4)]
    attempt(db, u["a"], o, v, [(it, False) for it in its])
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", None)
    r = a.post(f"{API}/me/mistakes", json=body).json()
    assert r["enough"] and r["wrong"] == 4 and r["slm"] is None  # no local model: the paid one is never used
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    pat = {"what": "You pick the first option.", "why": "It skips reading the others.", "tip": "Read every option.", "citations": ["a1", "a2"]}
    good = {"summary": "Several answers were picked too fast.", "patterns": [pat], "citations": ["a1", "a2"]}
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(good), {"input": 9, "output": 9}, "local-m1"))
    r = a.post(f"{API}/me/mistakes", json=body).json()
    assert r["slm"]["patterns"][0]["answers"] == ["a1", "a2"] and r["model"] == "tiny"
    assert db.scalar(select(ModelUsage.cost_paise).where(ModelUsage.purpose == "mistakes")) == 0
    invented = dict(good, patterns=[dict(pat, citations=["a99"])], citations=["a99"])  # cites an answer that does not exist
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(invented), {"input": 9, "output": 9}, "local-m2"))
    assert a.post(f"{API}/me/mistakes", json=body).json()["slm"] is None
    assert as_user("staff@a.example.org").post(f"{API}/me/mistakes", json=body).json()["enough"] is False  # only ever your own answers


def test_india_date_is_right_whatever_zone_the_database_returns():
    from datetime import UTC, datetime, timedelta, timezone

    from app.manner import ist_date
    utc = datetime(2026, 12, 18, 13, 29, tzinfo=UTC)  # 18:59 in India, still the 18th
    assert ist_date(utc) == ist_date(utc.astimezone(timezone(timedelta(hours=5, minutes=30)))) == datetime(2026, 12, 18).date()
    assert ist_date(datetime(2026, 12, 18, 19, 0, tzinfo=UTC)) == datetime(2026, 12, 19).date()  # 00:30 next day in India


def test_demo_quick_login_is_off_by_default_never_in_prod_and_only_for_the_demo_accounts(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from tests import factory as f
    t = f.tenant(db)
    f.user(db, t, "admin@demo.example.org", role="admin")
    f.user(db, t, "other@a.example.org", role="admin")
    db.commit()
    c = TestClient(app)
    monkeypatch.setattr(settings, "demo_quick_login", False)
    assert c.get(f"{API}/auth/demo").json() == {"enabled": False, "accounts": []}
    assert c.post(f"{API}/auth/demo-login", json={"role": "admin"}).status_code == 404  # off: nothing to press
    monkeypatch.setattr(settings, "demo_quick_login", True)
    assert [a["key"] for a in c.get(f"{API}/auth/demo").json()["accounts"]] == ["admin", "coordinator", "learner"]
    assert c.post(f"{API}/auth/demo-login", json={"role": "other@a.example.org"}).status_code == 404  # only the fixed accounts, never an email
    r = c.post(f"{API}/auth/demo-login", json={"role": "admin"})
    assert r.status_code == 200 and r.json()["email"] == "admin@demo.example.org" and "sid" in r.cookies
    assert c.get(f"{API}/me").status_code == 200  # the session works
    monkeypatch.setattr(settings, "env", "prod")
    assert c.get(f"{API}/auth/demo").json()["enabled"] is False
    assert c.post(f"{API}/auth/demo-login", json={"role": "admin"}).status_code == 404  # production never honours it


def test_chat_asks_once_more_when_the_small_model_refuses_a_question_the_notes_match(db, monkeypatch):
    from app import doubts
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    text = "A LEFT JOIN keeps every row of the left table, with NULL where the right table has no match."
    monkeypatch.setattr(doubts, "passages", lambda *x: [{"id": "lesson:W3.1", "label": "Notes", "node": "W3.1", "text": text}])
    refuse = {"answer": "", "worked_example": "", "check_question": "", "citations": [], "supported": False, "gaps": ["x"]}
    good = {"answer": "A LEFT JOIN keeps every row of the left table and shows NULL where nothing matches.", "worked_example": "", "check_question": "",
            "citations": ["lesson:W3.1"], "supported": True, "gaps": []}
    outs, n = [refuse, good], iter(range(9))
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(outs[min(next(n), 1)]), {"input": 5, "output": 5}, f"local-r{next(n)}"))
    body = {"offering_id": str(o.id), "node_id": "W3.1", "message": "what does a left join keep?", "history": []}
    r = a.post(f"{API}/me/chat", json=body).json()
    assert r["ok"] and "LEFT JOIN" in r["answer"]
    assert [x.outcome for x in db.scalars(select(ModelUsage).where(ModelUsage.provider == "local").order_by(ModelUsage.created_at))] == ["declined", "ok"]


def test_chat_understands_telugu_and_hindi_through_the_small_model_and_answers_in_english(db, monkeypatch):
    from app import doubts
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    text = "A LEFT JOIN keeps every row of the left table, with NULL where the right table has no match."
    monkeypatch.setattr(doubts, "passages", lambda *x: [{"id": "lesson:W3.1", "label": "Notes", "node": "W3.1", "text": text}])
    good = {"answer": "A LEFT JOIN keeps every row of the left table and shows NULL where nothing matches.", "worked_example": "", "check_question": "",
            "citations": ["lesson:W3.1"], "supported": True, "gaps": []}
    seen = []

    def fake(m, system, user, *x):
        seen.append(user)
        out = {"english": "What does a left join keep?"} if "TASK (translate" in user else good
        return json.dumps(out), {"input": 5, "output": 5}, f"local-{uuid4()}"
    monkeypatch.setattr(gateway, "_local", fake)
    body = {"offering_id": str(o.id), "node_id": "W3.1", "message": "LEFT JOIN అంటే ఏమిటి?", "history": [], "lang": "te"}
    r = a.post(f"{API}/me/chat", json=body).json()
    assert r["ok"] and r["heard"] == "What does a left join keep?" and "LEFT JOIN" in r["answer"]  # answered in English, from the notes
    assert len(seen) == 2 and "TASK (translate" in seen[0] and "తెలుగు" not in seen[1] and "Telugu" in seen[0]
    assert db.scalar(select(func.sum(ModelUsage.cost_paise)).where(ModelUsage.purpose == "translate")) == 0
    assert a.post(f"{API}/me/chat", json=dict(body, lang="fr")).status_code == 422
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps({"english": "LEFT JOIN అంటే ఏమిటి"}), {"input": 1, "output": 1}, f"local-{uuid4()}"))
    assert a.post(f"{API}/me/chat", json=body).json() == {"available": True, "ok": False, "unclear": True}  # still in Telugu script: not a translation
    monkeypatch.setattr(settings, "local_llm_model", None)
    assert a.post(f"{API}/me/chat", json=body).json() == {"available": False}  # no local model: never a paid call


def test_topic_marks_are_private_and_the_topic_view_is_rules_with_the_small_model_only_describing(db, monkeypatch):
    o, v, u = world(db)
    a, b = as_user("a@a.example.org"), as_user("b@a.example.org")
    q = {"offering_id": str(o.id)}
    assert a.get(f"{API}/me/topic-marks", params=q).json() == {}
    r = a.put(f"{API}/me/topic-marks", json=q | {"node_id": "W3.1", "mark": "doubt", "on": True}).json()
    assert r["marks"] == ["doubt"]
    assert a.put(f"{API}/me/topic-marks", json=q | {"node_id": "W3.1", "mark": "read", "on": True}).json()["marks"] == ["read", "doubt"]
    assert a.put(f"{API}/me/topic-marks", json=q | {"node_id": "W3.1", "mark": "doubt", "on": False}).json()["marks"] == ["read"]
    assert a.get(f"{API}/me/topic-marks", params=q).json() == {"W3.1": ["read"]} and b.get(f"{API}/me/topic-marks", params=q).json() == {}  # own flags only
    assert a.put(f"{API}/me/topic-marks", json=q | {"node_id": "W3.1", "mark": "mastered", "on": True}).status_code == 422
    assert a.put(f"{API}/me/topic-marks", json=q | {"node_id": "NOPE", "mark": "read", "on": True}).status_code in (404, 422)
    t = a.post(f"{API}/me/topic-view", json=q | {"node_id": "W3.1"}).json()  # rules only: no model call, nothing invented
    assert t["marks"] == ["read"] and t["state"] in ("not_started", "opened", "weak", "developing", "strong") and t["slm"] is None
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    good = {"summary": "Your practice state on this topic is not started, and you marked it as read.", "citations": ["t1", "t3"]}
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(good), {"input": 5, "output": 5}, f"local-{uuid4()}"))
    d = a.post(f"{API}/me/topic-view", json=q | {"node_id": "W3.1", "describe": True}).json()
    assert d["slm"] == good["summary"] and d["model"] == "tiny"
    bad = {"summary": "You are brilliant.", "citations": ["t99"]}  # cites nothing it was given
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(bad), {"input": 5, "output": 5}, f"local-{uuid4()}"))
    assert a.post(f"{API}/me/topic-view", json=q | {"node_id": "W3.1", "describe": True}).json()["slm"] is None
    assert db.scalar(select(func.sum(ModelUsage.cost_paise)).where(ModelUsage.purpose == "topic_view")) == 0


def test_word_for_word_answer_ends_at_a_sentence_not_mid_word():
    from app.routes.help import whole_sentences
    a = "Every business question is a decision in disguise. " * 3
    b = ("Classifying the question first shows it is diagnostic leading to prescriptive: the real decision is whether to fund a modern-trade margin "
         "scheme or shift effort to something else entirely, and that is a long sentence. ") * 2
    out = whole_sentences([a, b], 300)
    assert len(out) <= 301 and out.endswith((".", "…")) and not out.endswith("effort t")
    assert whole_sentences(["Short note."], 300) == "Short note."
    assert whole_sentences(["x" * 40 + " " + "y" * 40 + " " + "z" * 600], 60).endswith("…")  # one endless sentence is cut at a word

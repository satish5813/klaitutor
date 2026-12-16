"""The Ask Teacher assistant: how it learns (approved answers, repeats, training set), a free local model for drafts,
and how learners answer (manner-v1: counts and plain tips, class totals only for 3 or more learners)."""
import json

import httpx
import pytest
from sqlalchemy import select

from app import gateway
from app.config import settings
from app.models import ModelUsage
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
    monkeypatch.setattr(gateway, "_local", lambda *x: (json.dumps(memory), {"input": 5, "output": 5}, "local-e2"))
    assert a.post(f"{API}/me/explain", json=body).json() == {"available": True, "ok": False}  # not backed by the notes: use the other options

"""Step 19 · doubts: FAQ first at zero model calls, scoped search, grounded drafts, faculty desk, privacy, exams."""
from datetime import UTC, datetime

from sqlalchemy import func, select

from app import curriculum
from app.config import settings
from app.models import Tenant, Attempt, CourseVersion, Doubt, Faq, ModelUsage, SourceDocument, SourcePage
from tests import factory as f
from tests.conftest import as_user
from tests.test_05_07_curriculum import SPEC
from tests.test_16_diagnostics import world

API = "/api/v1"


def ask(cl, o, q, node="W3.1", **kw):
    return cl.post(f"{API}/doubts", json={"offering_id": str(o.id), "node_id": node, "question": q, **kw})


def test_known_question_costs_zero_model_calls(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    o, _, _ = world(db)
    cl = as_user("a@a.example.org")
    sug = cl.get(f"{API}/faqs", params={"offering_id": str(o.id), "node_id": "W3.1", "q": "count star no orders"}).json()
    assert not sug["paused"] and sug["items"][0]["question"].startswith("Why does COUNT(*)")
    d = ask(cl, o, "why does COUNT(*) give 1 for a customer that has no orders?").json()
    t = d["messages"][-1]
    assert t["source"] == "faq" and "COUNT(o.id)" in t["text"] and t["citations"] and d["status"] == "answered"
    assert db.scalar(select(func.count()).select_from(ModelUsage)) == 0 and db.scalar(select(Doubt.model_calls)) == 0
    te = ask(cl, o, "When should I use LEFT JOIN instead of INNER JOIN?", language="te").json()["messages"][-1]
    assert te["source"] == "faq" and "Telugu answer is not available" in te["note"]  # language switch falls back honestly
    fb = cl.post(f"{API}/doubts/{d['id']}/feedback", json={"helpful": True}).json()
    assert fb["helpful"] is True and db.scalar(select(Faq.helpful).where(Faq.id == t["faq_id"])) == 1


def test_notes_search_then_faculty_question_when_no_evidence(db):
    o, _, _ = world(db)
    cl = as_user("a@a.example.org")
    d = ask(cl, o, "A class register and homework box analogy for LEFT JOIN students homework sheets").json()
    t = d["messages"][-1]
    assert t["source"] == "notes" and t["citations"][0]["id"].startswith("lesson:W3.1") and "register" in t["text"]
    none = ask(cl, o, "What is the capital of Mongolia?", node=None).json()
    last = none["messages"][-1]
    assert none["status"] == "awaiting_faculty" and last["source"] == "none" and "sent your question to your teacher" in last["text"]
    fu = cl.post(f"{API}/doubts/{d['id']}/messages", json={"text": "Why does COUNT(*) give 1 for a customer with no orders?"}).json()
    assert len(fu["messages"]) == 4 and fu["messages"][-1]["source"] == "faq"  # follow-up stays in the thread
    nh = cl.post(f"{API}/doubts/{d['id']}/feedback", json={"helpful": False}).json()
    assert nh["can_escalate"] is True
    assert cl.post(f"{API}/doubts/{d['id']}/escalate").json()["status"] == "awaiting_faculty"


def test_no_cross_course_leak(db):
    o, v, u = world(db)
    t = v.tenant_id
    o2 = f.offering(db, db.get(Tenant, t), code="C2")
    v2 = db.get(CourseVersion, o2.current_version_id)
    curriculum.import_course_json(db, v2, SPEC)
    db.add(Faq(tenant_id=t, version_id=v2.id, node_id="W3.1", language="en", question="What is the secret marmalade join rule?", answer="OTHER COURSE",
               citations=[{"id": "x"}], origin="curated", status="approved", supported=True, created_at=datetime.now(UTC)))
    doc = SourceDocument(tenant_id=t, course_id=o2.course_id, kind="notes", filename="other.pdf", content_type="application/pdf", size_bytes=1,
                         sha256="0" * 64, rights="owned", status="extracted")
    db.add(doc)
    db.flush()
    db.add(SourcePage(tenant_id=t, document_id=doc.id, page_no=1, text="marmalade join rule secret other course passage"))
    blocked = SourceDocument(tenant_id=t, course_id=o.course_id, kind="notes", filename="pending.pdf", content_type="application/pdf", size_bytes=1,
                             sha256="1" * 64, rights="permission_pending", status="extracted")
    db.add(blocked)
    db.flush()
    db.add(SourcePage(tenant_id=t, document_id=blocked.id, page_no=1, text="marmalade join rule secret unlicensed passage"))
    db.commit()
    d = ask(as_user("a@a.example.org"), o, "What is the secret marmalade join rule?").json()
    msg = d["messages"][-1]
    assert "OTHER COURSE" not in str(d) and "other course passage" not in str(d) and "unlicensed" not in str(d)
    assert msg["source"] == "none" and d["status"] == "awaiting_faculty"
    sug = as_user("a@a.example.org").get(f"{API}/faqs", params={"offering_id": str(o.id), "q": "marmalade"}).json()
    assert all("marmalade" not in i["question"] for i in sug["items"])


def test_generated_answers_stay_private_and_unsupported_cannot_be_shared(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    d = ask(a, o, "what happens to unmatched rows").json()
    t = d["messages"][-1]
    assert t["source"] == "ai_draft" and "not yet checked" in t["note"] and t["citations"] and d["status"] == "answered"
    draft = db.get(Faq, t["faq_id"])
    assert draft.status == "draft" and draft.owner_id == u["a"].id and draft.supported
    assert db.scalar(select(func.count()).select_from(ModelUsage)) == 1
    b = as_user("b@a.example.org")
    sug = b.get(f"{API}/faqs", params={"offering_id": str(o.id), "node_id": "W3.1", "q": "what happens to unmatched rows"}).json()
    assert all(i["id"] != t["faq_id"] for i in sug["items"])  # another learner never sees a private draft
    assert ask(b, o, "what happens to unmatched rows").json()["messages"][-1]["source"] != "faq"
    co = as_user("staff@a.example.org")
    desk = co.get(f"{API}/faculty/doubts", params={"offering_id": str(o.id)}).json()
    assert any(x["id"] == t["faq_id"] for x in desk["drafts"])
    bad = co.post(f"{API}/faculty/faqs/{t['faq_id']}/approve", json={"question": "Asking for a@a.example.org: why?", "answer": "ok"}).json()
    assert bad["error"]["code"] == "not_deidentified"
    clean = {"question": "Why does a LEFT JOIN keep customers with no orders?", "answer": draft.answer}
    ok = co.post(f"{API}/faculty/faqs/{t['faq_id']}/approve", json=clean).json()
    db.expire_all()
    assert ok["status"] == "approved" and db.get(Faq, t["faq_id"]).owner_id is None
    unsupported = Faq(tenant_id=v.tenant_id, version_id=v.id, node_id="W3.1", language="en", question="q?", answer="a", citations=[], origin="generated",
                      status="draft", supported=False, owner_id=u["a"].id, created_at=datetime.now(UTC))
    db.add(unsupported)
    db.commit()
    r = co.post(f"{API}/faculty/faqs/{unsupported.id}/approve", json={"question": "Why?", "answer": "Because."}).json()
    assert r["error"]["code"] == "unsupported_answer" and db.get(Faq, unsupported.id).status == "draft"


def test_ai_off_never_calls_a_model(db):
    o, _, _ = world(db)
    d = ask(as_user("a@a.example.org"), o, "what happens to unmatched rows").json()
    assert d["messages"][-1]["source"] == "none" and db.scalar(select(func.count()).select_from(ModelUsage)) == 0


def test_faculty_answer_publishes_deidentified_faq(db):
    o, _, u = world(db)
    d = ask(as_user("a@a.example.org"), o, "What is the capital of Mongolia?", node=None).json()
    co = as_user("staff@a.example.org")
    u["a"].display_name = "Ravi Teja"
    db.commit()
    name = "ravi"
    bad = co.post(f"{API}/faculty/doubts/{d['id']}/answer", json={"text": "Ulaanbaatar.", "publish_question": f"{name} asked: capital of Mongolia?"}).json()
    assert bad["error"]["code"] == "not_deidentified"
    r = co.post(f"{API}/faculty/doubts/{d['id']}/answer", json={"text": "Ulaanbaatar. (Not part of this course.)",
                                                                  "publish_question": "What is the capital of Mongolia?"}).json()
    assert r["status"] == "answered" and r["faq_id"] and r["messages"][-1]["role"] == "faculty"
    again = ask(as_user("b@a.example.org"), o, "capital of Mongolia?", node=None).json()["messages"][-1]
    assert again["source"] == "faq" and again["text"].startswith("Ulaanbaatar")
    mine = as_user("a@a.example.org").get(f"{API}/doubts/{d['id']}").json()
    assert mine["messages"][-1]["text"].startswith("Ulaanbaatar") and "learner" not in mine


def test_doubt_boundaries_and_exam_pause(db):
    o, v, u = world(db)
    a = as_user("a@a.example.org")
    d = ask(a, o, "When should I use LEFT JOIN instead of INNER JOIN?").json()
    assert as_user("b@a.example.org").get(f"{API}/doubts/{d['id']}").status_code == 404
    assert as_user("x@b.example.org").get(f"{API}/doubts/{d['id']}").status_code == 404
    assert as_user("b@a.example.org").get(f"{API}/faculty/doubts", params={"offering_id": str(o.id)}).status_code == 404
    assert as_user("b@a.example.org").post(f"{API}/faculty/doubts/{d['id']}/answer", json={"text": "hi"}).status_code == 404
    staff = as_user("staff@a.example.org").post(f"{API}/doubts", json={"offering_id": str(o.id), "question": "hello there"}).json()
    assert staff["error"]["code"] == "learners_only"
    assert ask(a, o, "x").status_code == 422
    now = datetime.now(UTC)
    db.add(Attempt(tenant_id=v.tenant_id, user_id=u["a"].id, offering_id=o.id, version_id=v.id, kind="exam", status="in_progress", started_at=now,
                   updated_at=now, state={}))
    db.commit()
    assert ask(a, o, "When should I use LEFT JOIN instead of INNER JOIN?").json()["error"]["code"] == "help_paused"
    assert a.get(f"{API}/faqs", params={"offering_id": str(o.id)}).json() == {"paused": True, "items": []}
    assert a.post(f"{API}/doubts/{d['id']}/messages", json={"text": "and then?"}).json()["error"]["code"] == "help_paused"

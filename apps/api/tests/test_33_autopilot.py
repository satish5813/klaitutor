"""Automatic course setup: after the handout upload every step runs by itself up to the one staff review."""
import pytest
from sqlalchemy import select

from app import autopilot
from app.config import settings
from app.models import Asset, Item, KnowledgeEdge, SourceDocument
from tests import factory as f
from tests.conftest import as_user
from tests.test_08_09_generation import no_network  # noqa: F401  (fixture)

API = "/api/v1"
PAGE = ("26EX7001 Pricing Studio\nPrerequisites: 26EX1001 Costing\nModule 1 Price basics\nWeek 1 Cost plus pricing\nWeek 2 Value pricing\n"
        "Module 2 Price tests\nWeek 3 Price experiments\nCO1 Set a price from costs and value")


@pytest.mark.usefixtures("no_network")
def test_autopilot_runs_to_review_and_waits_for_real_ai(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    t = f.tenant(db)
    f.user(db, t, "adm@p.example.org", "admin")
    f.user(db, t, "fac@p.example.org", "faculty")
    db.commit()
    c = as_user("adm@p.example.org")
    course = c.post(f"{API}/courses", json={"code": "26EX7001", "title": "Pricing Studio"}).json()
    vid = course["versions"][0]["id"]
    up = c.post(f"{API}/courses/{course['id']}/sources", data={"kind": "handout", "rights": "owned"},
                files={"file": ("page.txt", PAGE.encode(), "text/plain")}).json()
    assert up["status"] == "needs_review"  # it names its prerequisite course's code too
    assert as_user("fac@p.example.org").post(f"{API}/versions/{vid}/autopilot").status_code == 403

    # Without real AI: files, topics, structure and prerequisites are done; material waits for a key (sample drafts are not used).
    assert c.post(f"{API}/versions/{vid}/autopilot").status_code == 202
    s = c.get(f"{API}/versions/{vid}/steps").json()
    assert s["autopilot"]["state"] == "waiting_for_ai" and s["steps"][0]["state"] == "done", s["autopilot"]
    assert db.scalar(select(SourceDocument).where(SourceDocument.course_id == course["id"])).status == "extracted"
    assert not db.scalars(select(Asset).where(Asset.version_id == vid)).all()
    assert c.post(f"{API}/versions/{vid}/autopilot").json()["state"] == "waiting_for_ai"  # nothing new to do yet

    # With AI on it carries on by itself: AI reading, material for every topic, questions; then stops for the staff review.
    monkeypatch.setattr(autopilot, "ai_on", lambda db, tenant_id: True)
    assert c.post(f"{API}/versions/{vid}/autopilot").status_code == 202
    s = c.get(f"{API}/versions/{vid}/steps").json()
    rec = s["autopilot"]
    assert rec["state"] == "done", rec
    assert [x["step"] for x in rec["log"]][-1] == "review"
    kinds = {a.kind for a in db.scalars(select(Asset).where(Asset.version_id == vid))}
    assert {"lesson", "slide_deck", "mindmap"} <= kinds
    assert db.scalars(select(Item).where(Item.version_id == vid)).all()
    assert all(e.status == "approved" for e in db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == vid)))
    assert s["steps"][5]["state"] == "todo"  # nothing is published: staff review and publish


def test_autopilot_pauses_when_ai_budget_runs_out(db, monkeypatch):
    from app import gateway
    t = f.tenant(db)
    f.user(db, t, "adm@q.example.org", "admin")
    db.commit()
    c = as_user("adm@q.example.org")
    course = c.post(f"{API}/courses", json={"code": "26EX7002", "title": "Pricing Studio"}).json()
    vid = course["versions"][0]["id"]
    page = PAGE.replace("7001", "7002").encode()
    c.post(f"{API}/courses/{course['id']}/sources", data={"kind": "handout", "rights": "owned"}, files={"file": ("page.txt", page, "text/plain")})
    monkeypatch.setattr(autopilot, "ai_on", lambda db, tenant_id: True)

    def no_budget(*a, **k):
        raise gateway.AiUnavailable("Budget cap reached")
    monkeypatch.setattr(autopilot.intake, "read", no_budget)
    c.post(f"{API}/versions/{vid}/autopilot")
    rec = c.get(f"{API}/versions/{vid}/steps").json()["autopilot"]
    assert rec["state"] == "paused" and "Budget cap reached" in rec["error"]
    assert "3 topics" in c.get(f"{API}/versions/{vid}/steps").json()["steps"][0]["summary"]  # the rule steps before it stay done


def test_jobs_run_in_a_background_thread_without_a_worker(monkeypatch):
    from app import jobs
    started, ran = [], []
    monkeypatch.setattr(settings, "jobs_in_background", True)
    monkeypatch.setattr(jobs, "run_job", lambda jid: ran.append(jid))
    monkeypatch.setattr(jobs.threading, "Thread", lambda target, args, **k: type("T", (), {"start": lambda self: started.append(args)})())
    jobs.dispatch("a", "b")
    assert started == [(["a", "b"],)] and ran == []  # the request returns; the thread does the work
    jobs.dispatch("c", wait=True)
    assert ran == ["c"]


def test_outline_placeholders_are_rewritten_when_ai_is_back(db, monkeypatch):
    from app import builds, gateway
    from tests.test_08_09_generation import setup
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    c, _, vid, _ = setup(db)
    body = {"version_id": vid, "node_ids": ["W3.1"], "formats": ["lesson"]}
    real = gateway.generate

    def capped(*a, **k):
        raise gateway.AiUnavailable("Budget cap reached")
    monkeypatch.setattr(builds.gateway, "generate", capped)
    c.post(f"{API}/builds", json=body)  # same settings, AI stopped: only an outline, marked for review
    a = db.scalar(select(Asset).where(Asset.version_id == vid, Asset.kind == "lesson", Asset.node_id == "W3.1"))
    assert a.origin == "template"
    monkeypatch.setattr(builds.gateway, "generate", real)
    c.post(f"{API}/builds", json=body)  # same fingerprint, but an outline is never reused
    db.expire_all()
    assert db.get(Asset, a.id).origin == "fixture"

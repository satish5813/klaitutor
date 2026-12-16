"""Step 27 · the pilot journey from a clean database, through the API only (plus the curated authoring bundle that stands
in for faculty writing the remaining material): upload → review → publish → map → diagnostic → targeted lesson →
alternative → unseen retest → delayed recall → faculty evidence. Run once with fixture AI and once with AI off."""
import uuid

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.content.seed import LESSONS, seed_content
from app.models import Asset, AuditLog, Course, CourseVersion, KnowledgeState, ModelUsage, Response, ReviewSchedule
from tests import factory as f
from tests.conftest import as_user
from tests.pdfs import make_pdf
from tests.test_05_07_curriculum import SPEC
from tests.test_16_diagnostics import answer, run
from tests.test_24_retention import make_due

API = "/api/v1"
NOTES = ("Week 3 Joins. A LEFT JOIN keeps every customer even without orders; unmatched order columns are NULL. "
         "Joining orders to order lines repeats each order once per line (fan-out), so sums can double count. "
         "Foreign keys link orders.customer_id to customers.id.")


def state(db, uid, node):
    db.expire_all()
    s = db.scalar(select(KnowledgeState).where(KnowledgeState.user_id == uid, KnowledgeState.node_id == node))
    return s.status if s else "unknown"


def journey(db, monkeypatch, mode):
    monkeypatch.setattr(settings, "ai_mode", mode)
    t = f.tenant(db)
    for email, role in (("admin@a.example.org", "admin"), ("co@a.example.org", "coordinator"), ("fac@a.example.org", "faculty")):
        f.user(db, t, email, role)
    stu = f.user(db, t, "s1@a.example.org")
    db.commit()
    adm, co, fac, cl = (as_user(e) for e in ("admin@a.example.org", "co@a.example.org", "fac@a.example.org", "s1@a.example.org"))

    # 1 upload: course, outline, source document
    course = adm.post(f"{API}/courses", json={"code": SPEC["code"], "title": SPEC["title"], "discipline": "management"}).json()
    vid = course["versions"][0]["id"]
    c = db.get(Course, uuid.UUID(course["id"]))
    c.settings = {**(c.settings or {}), "readiness": {"required": False}}  # this journey is about the course itself; test_47 covers readiness
    db.commit()
    assert adm.post(f"{API}/versions/{vid}/outline/import", json=SPEC).status_code == 200
    doc = adm.post(f"{API}/courses/{course['id']}/sources", data={"kind": "notes", "rights": "owned"},
                   files={"file": ("week3.pdf", make_pdf([NOTES]), "application/pdf")}).json()
    assert adm.get(f"{API}/sources/{doc['id']}").json()["status"] == "extracted"
    assert adm.post(f"{API}/versions/{vid}/approve-structure").status_code == 200

    # 2 review: faculty-authored bundle for the slice (slides, items, alternatives), then the W3.1 lesson is rebuilt:
    # a fixture AI draft or, with AI off, an empty skeleton. Either way faculty edit it and accept it before release.
    v = db.get(CourseVersion, uuid.UUID(vid))
    seed_content(db, v)
    db.commit()
    b = adm.post(f"{API}/builds", json={"version_id": vid, "node_ids": ["W3.1"], "formats": ["lesson"]}).json()
    assert b["status"] == "done" and b["totals"]["model_calls"] == (1 if mode == "fixture" else 0)
    db.expire_all()
    lesson = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == "lesson:W3.1:standard:en"))
    assert lesson.status in ("draft", "needs_review") and lesson.origin == ("fixture" if mode == "fixture" else "template")
    blocked = co.get(f"{API}/versions/{vid}/release-check").json()
    assert not blocked["ready"]
    text = next(x for x in LESSONS if (x["node"], x["level"], x["language"]) == ("W3.1", "standard", "en"))
    rv = fac.put(f"{API}/assets/{lesson.id}", json={"content": text, "note": "authored from the approved notes"})
    assert rv.status_code == 200, rv.text
    acc = fac.post(f"{API}/review/asset/{lesson.id}", json={"decision": "accept"})
    assert acc.status_code == 200, acc.text
    # the course team states which evidence dimensions this course assesses (rule input, audited)
    pol = {"applicable": ["conceptual", "application", "higher_reasoning", "independence", "explanation"], "critical": ["application"]}
    assert fac.put(f"{API}/courses/{course['id']}/mastery-policy", json=pol).status_code == 403
    assert co.put(f"{API}/courses/{course['id']}/mastery-policy", json={**pol, "critical": ["retention"]}).status_code == 422
    pol["applicable"] = ["conceptual", "application", "independence"]  # the pilot slice assesses these for building blocks
    assert co.put(f"{API}/courses/{course['id']}/mastery-policy", json=pol).status_code == 200

    # 3 publish: an admin confirms outcomes from a cited document, the coordinator releases to an offering
    outcomes = [{"kind": "CO", "code": f"CO{i}", "text": f"Course outcome {i} (test statement)", "target_btl": 3} for i in range(1, 7)]
    r = adm.put(f"{API}/versions/{vid}/mappings", json={
        "outcomes": [*outcomes, {"kind": "PO", "code": "PO1", "text": "Apply analytics to decisions", "official": True,
                                 "source": "Test programme handbook p4"}],
        "links": [{"co": f"CO{i}", "po": "PO1", "strength": 2, "approved": True} for i in range(1, 7)]})
    assert r.status_code == 200, r.text
    rc = co.get(f"{API}/versions/{vid}/release-check").json()
    assert rc["ready"], rc["blockers"]
    o = f.offering(db, t, code="PILOT", version=False)
    o.course_id = uuid.UUID(course["id"])
    db.commit()
    assert co.post(f"{API}/versions/{vid}/publish", json={"offering_ids": [str(o.id)], "label": "Pilot"}).status_code == 200
    assert co.post(f"{API}/admin/enrollments", json={"user_id": str(stu.id), "offering_id": str(o.id)}).status_code == 201

    # 4 map
    m = cl.get(f"{API}/offerings/{o.id}/my-map").json()
    assert {"W3.1", "F4", "W7.2"} <= {n["id"] for n in m["nodes"]}
    mat = {n["id"]: n.get("material") for n in m["nodes"]}
    assert mat["W3.1"] == "ready" and mat["W7.2"] == "ready" and "in_preparation" in mat.values()  # incomplete topics are labelled

    # 5 diagnostic: the joins gap traces back to foreign keys
    done, seen = run(db, cl, o, "W3.1", {"W3.1": [False, False], "F4": [False, False], "F3": [True]})
    assert done["result"]["earliest_gap"] == ["F4"] and state(db, stu.id, "F4") == "support"

    # 6 targeted lesson
    plan = cl.get(f"{API}/me/plan", params={"offering_id": str(o.id), "node": "W3.1"}).json()
    assert plan["next"]["action"] == "remediate" and plan["next"]["target"] == "F4"
    mat = cl.get(f"{API}/nodes/F4/assets", params={"offering_id": str(o.id)}).json()
    assert mat["lessons"] and all("checks" not in x["content"] for x in mat["lessons"])

    # 7 alternative explanation
    h = cl.post(f"{API}/me/help", json={"offering_id": str(o.id), "node_id": "F4"}).json()
    assert h["action"] == "alternative" and h["primary"]["asset_id"]
    method = h["primary"]["method"]
    assert cl.put(f"{API}/position", json={"offering_id": str(o.id), "node_id": "F4", "format": method, "position": {"index": 1}}).status_code == 200
    cl.post(f"{API}/me/method-feedback", json={"offering_id": str(o.id), "node_id": "F4", "method": method, "outcome": "helped"})

    # 8 unseen retest: practice includes a question the diagnostic never asked (another context), then the rules decide
    diag_ids = {r.item_id for r in db.scalars(select(Response).where(Response.attempt_id == uuid.UUID(done["id"])))}
    asked = []
    for _ in range(3):
        a = cl.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "F4", "kind": "practice"}).json()
        while (q := a.get("question")) and q["node"] == "F4" and len(asked) < 6:
            asked.append(uuid.UUID(q["id"]))
            a = cl.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q["id"], "answer": answer(db, q, True)}).json()
            if set(asked) - diag_ids and len(set(asked)) >= 3:
                break
        cl.post(f"{API}/attempts/{a['id']}/finish")
        ev = cl.post(f"{API}/attempts/{a['id']}/evaluate").json()
        if state(db, stu.id, "F4") == "verified":
            break
    assert set(asked) - diag_ids, "the retest must include an unseen question"
    f4 = next(n for n in ev["nodes"] if n["node"] == "F4")
    assert f4["mastery"]["status"] == "verified" and f4["mastery"]["transfer"] and f4["decision_id"]

    # 9 delayed recall: scheduled on verification; when due, an unseen-first question; success lengthens the interval
    s = db.scalar(select(ReviewSchedule).where(ReviewSchedule.user_id == stu.id, ReviewSchedule.node_id == "F4"))
    assert s and s.stage == 0
    assert cl.get(f"{API}/me/due", params={"offering_id": str(o.id)}).json()["due"] == []
    make_due(db, s)
    due = cl.get(f"{API}/me/due", params={"offering_id": str(o.id)}).json()["due"]
    assert due and due[0]["node"] == "F4"
    r = cl.post(f"{API}/review/{due[0]['id']}/complete", json={"answer": answer(db, due[0]["question"], True)}).json()
    assert r["correct"] and r["stage"] == 1 and r["interval_days"] == 3

    # 10 faculty evidence: the learner's map, timeline and recall are visible to staff and audited; learners cannot see it
    ev_url = f"{API}/faculty/cohorts/{o.id}/learners/{stu.id}"
    fv = fac.get(ev_url).json()
    assert next(n for n in fv["nodes"] if n["id"] == "F4")["status"] == "verified"
    assert {"diagnostic", "practice", "review"} <= {x["kind"] for x in fv["timeline"]} and fv["recalls"][0]["node"] == "F4"
    assert cl.get(ev_url).status_code == 404 and cl.get(f"{API}/faculty/cohorts/{o.id}").status_code == 404
    assert cl.post(f"{API}/versions/{vid}/publish", json={}).status_code == 403
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "evidence.access", AuditLog.target_type == "learner")) == 1

    # AI on or off, the learner's questions still get an answer path; with AI off nothing is ever sent to a model
    d = cl.post(f"{API}/doubts", json={"offering_id": str(o.id), "node_id": "F4", "question": "Which table holds the foreign key?"}).json()
    assert d["messages"][-1]["source"] in ("faq", "notes", "ai_draft", "none")
    usage = list(db.scalars(select(ModelUsage)))
    if mode == "off":
        assert usage == []
    else:
        assert usage and all(u.provider == "fixture" and u.cost_paise == 0 for u in usage)
    return locals()



@pytest.mark.parametrize("mode", ["fixture", "off"])
def test_pilot_journey(db, monkeypatch, mode):
    w = journey(db, monkeypatch, mode)
    assert w["stu"].email == "s1@a.example.org"

"""Step 13 · question bank, rubrics, blueprints, discipline weights, variants."""
from sqlalchemy import select

from app import bank, gateway
from app.config import settings
from app.content.seed import seed_content
from app.models import CourseVersion, Item
from tests import factory as f
from tests.conftest import as_user

API = "/api/v1"


def world(db):
    t = f.tenant(db)
    o = f.offering(db, t)
    draft = CourseVersion(tenant_id=t.id, course_id=o.course_id, number=2, status="draft", label="v2")
    db.add(draft)
    db.flush()
    seed_content(db, draft)
    seed_content(db, db.get(CourseVersion, o.current_version_id))
    f.user(db, t, "co@a.example.org", "coordinator")
    f.user(db, t, "fac@a.example.org", "faculty")
    f.user(db, t, "aud@a.example.org", "auditor")
    f.enroll(db, f.user(db, t, "stu@a.example.org"), o)
    f.user(db, f.tenant(db, "uni-b"), "co@b.example.org", "coordinator")
    db.commit()
    return o, draft


MCQ = {"external_id": "Q-NEW-1", "type": "mcq", "knowledge_ids": ["W3.1"], "co_code": "CO2", "btl": 2, "difficulty": 2, "marks": 1,
       "stem": {"text": "Which join keeps every customer?", "options": ["INNER JOIN", "LEFT JOIN", "CROSS JOIN"]},
       "scoring": {"key": [1], "solution": "LEFT JOIN keeps every row of the left table.", "distractor_tags": {"0": "M-JOIN-INNER-DROP"}},
       "hints": ["Which join keeps unmatched rows?"]}


def codes(r):
    assert r.status_code == 422, r.text
    return {x["code"] for x in r.json()["error"]["details"]["problems"]}


def test_rejects_duplicate_options_invalid_key_missing_rubric_leaks(db):
    _, v = world(db)
    co = as_user("co@a.example.org")
    url = f"{API}/versions/{v.id}/items"
    assert co.post(url, json=MCQ).status_code == 201
    assert "duplicate_options" in codes(co.post(url, json={**MCQ, "external_id": "D1", "stem": {**MCQ["stem"], "options": ["LEFT JOIN", "left  join", "X"]}}))
    assert "invalid_key" in codes(co.post(url, json={**MCQ, "external_id": "D2", "scoring": {**MCQ["scoring"], "key": [7]}}))
    assert "invalid_key" in codes(co.post(url, json={**MCQ, "external_id": "D3", "scoring": {**MCQ["scoring"], "key": [0, 1]}}))
    assert "invalid_distractor_tag" in codes(co.post(url, json={**MCQ, "external_id": "D4", "scoring": {**MCQ["scoring"], "distractor_tags": {"1": "M"}}}))
    case = {**MCQ, "external_id": "D5", "type": "case", "stem": {"text": "Write a memo on the funnel leak."}, "scoring": {"solution": "x"}}
    assert "missing_rubric" in codes(co.post(url, json=case))
    assert "missing_rubric" in codes(co.post(url, json={**case, "rubric_id": "R-NOPE"}))
    assert co.post(url, json={**case, "rubric_id": "R-CASE"}).status_code == 201
    assert "leaked_answer" in codes(co.post(url, json={**MCQ, "external_id": "D6", "stem": {**MCQ["stem"], "answer": 1}}))
    assert "leaked_answer" in codes(co.post(url, json={**MCQ, "external_id": "D7", "hints": ["LEFT JOIN keeps every row of the left table."]}))
    assert "leaked_answer" in codes(co.post(url, json={**MCQ, "external_id": "LK1", "hints": ["Think first. Answer: LEFT"]}))
    assert co.post(url, json={**MCQ, "external_id": "LK2", "hints": ["Rows for a key = product of both counts."]}).status_code == 201  # prose, not a label
    assert "leaked_answer" in codes(co.post(url, json={**MCQ, "external_id": "D8", "stem": {**MCQ["stem"], "options": ["INNER", "LEFT (correct)", "CROSS"]}}))
    assert "impossible_total" in codes(co.post(url, json={**MCQ, "external_id": "D9", "marks": 0}))
    coding = {**MCQ, "external_id": "D10", "type": "coding", "stem": {"text": "List customers", "schema": "customers(id,name)"},
              "scoring": {"setup_sql": "create table customers(id int);", "expected_query": "select nope from customers"}}
    assert "invalid_key" in codes(co.post(url, json=coding))
    assert co.post(url, json=MCQ).json()["error"]["code"] == "item_exists"


def test_blueprint_totals_and_practice_controlled_split(db):
    _, v = world(db)
    co = as_user("co@a.example.org")
    url = f"{API}/versions/{v.id}/blueprints"
    bp = {"external_id": "BP-X", "title": "x", "kind": "module", "controlled": True, "max_attempts": 1, "duration_min": 30, "total_marks": 10,
          "cells": [{"knowledge_id": "W3.1", "count": 3, "marks": 4}, {"knowledge_id": "F4", "count": 1, "marks": 1}]}
    r = co.post(url, json=bp)
    assert r.status_code == 422 and {"impossible_total"} <= {x["code"] for x in r.json()["error"]["details"]["problems"]}
    unbounded = co.post(url, json={**bp, "total_marks": 5, "max_attempts": None}).json()["error"]["details"]["problems"]
    assert "unbounded_controlled" in {x["code"] for x in unbounded}
    ok = co.post(url, json={**bp, "total_marks": 5})
    assert ok.status_code == 201 and ok.json()["problems"] == []
    # make every W3.1 item practice-only: the controlled blueprint can no longer be filled, the practice one still can
    for it in db.scalars(select(Item).where(Item.version_id == v.id)):
        if "W3.1" in it.knowledge_ids:
            it.mode = "practice"
    db.commit()
    chk = co.get(f"{API}/blueprints/{ok.json()['id']}/check").json()["problems"]
    assert "insufficient_items" in {x["code"] for x in chk}
    prac = next(b for b in co.get(url).json() if b["external_id"] == "PRAC-W3.1")
    assert prac["problems"] == []


def test_discipline_weights_and_law_disables_coding(db):
    o, v = world(db)
    co = as_user("co@a.example.org")
    url = f"{API}/courses/{o.course_id}/assessment-settings"
    assert "weights_not_100" in codes(co.put(url, json={"weights": {"mcq": 50, "case": 40}}))
    assert "disabled_has_weight" in codes(co.put(url, json={"weights": {"mcq": 60, "coding": 40}, "disabled_types": ["coding"]}))
    law = {"weights": {"mcq": 20, "short": 30, "case": 40, "oral": 10}, "disabled_types": ["coding"]}
    assert co.put(url, json=law).json()["weights"]["case"] == 40
    coding = {**MCQ, "external_id": "C1", "type": "coding", "stem": {"text": "List customers"},
              "scoring": {"setup_sql": "create table c(id int);", "expected_query": "select id from c"}}
    assert "type_disabled" in codes(co.post(f"{API}/versions/{v.id}/items", json=coding))
    assert as_user("fac@a.example.org").put(url, json=law).status_code == 403


def test_parametric_variants_are_computed_and_validated(db):
    _, v = world(db)
    co = as_user("co@a.example.org")
    base = db.scalar(select(Item).where(Item.version_id == v.id, Item.external_id == "Q-F7-3"))
    r = co.post(f"{API}/items/{base.id}/variants", json={"count": 4}).json()
    assert len(r["created"]) == 4 and r["rejected"] == []
    for it in r["created"]:
        n, d = [int(x) for x in it["stem"]["text"].split(" trial")[0].split(" of ")]
        assert abs(it["scoring"]["answer"] - round(n / d * 100, 4)) < 1e-9
        assert "{" not in it["stem"]["text"] and it["variant_of"] == "Q-F7-3" and it["status"] == "draft"
        assert bank.validate_item(it, set()) == []
    again = co.post(f"{API}/items/{base.id}/variants", json={"count": 4}).json()["created"]
    assert not {x["stem"]["text"] for x in again} & {x["stem"]["text"] for x in r["created"]}  # no duplicates
    plain = db.scalar(select(Item).where(Item.version_id == v.id, Item.external_id == "Q-F7-1"))
    assert co.post(f"{API}/items/{plain.id}/variants", json={"count": 2}).json()["error"]["code"] == "not_parametric"


def test_model_drafted_items_go_through_validators(db, monkeypatch):
    _, v = world(db)
    co = as_user("co@a.example.org")
    url = f"{API}/versions/{v.id}/items/generate"
    assert co.post(url, json={"knowledge_id": "W3.1"}).json()["error"]["code"] == "ai_unavailable"
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    r = co.post(url, json={"knowledge_id": "W3.1"}).json()
    assert len(r["created"]) == 1 and r["created"][0]["status"] == "draft" and "needs review" in r["created"][0]["source"]
    bad = {"type": "mcq", "stem": "Pick one", "knowledge_ids": ["W3.1"], "bloom_rationale": "", "difficulty": 2, "solution": "s", "rubric": [],
           "options": ["Same", "same"], "key": [0], "distractor_reasons": [], "misconception_ids": [], "citations": []}
    monkeypatch.setattr(gateway, "generate", lambda *a, **k: gateway.GenResult("ok", {"items": [bad]}, provider="fixture"))
    r = co.post(url, json={"knowledge_id": "W3.1"}).json()
    assert r["created"] == [] and "duplicate_options" in {p["code"] for p in r["rejected"][0]["problems"]}


def test_roles_revisions_and_keys_stay_server_side(db):
    o, v = world(db)
    url = f"{API}/versions/{v.id}/items"
    assert as_user("stu@a.example.org").get(url).status_code == 403
    aud = as_user("aud@a.example.org")
    assert aud.get(url).status_code == 200
    assert aud.post(url, json=MCQ).status_code == 403
    assert as_user("co@b.example.org").get(url).status_code == 404
    published = db.get(CourseVersion, o.current_version_id)
    assert as_user("co@a.example.org").post(f"{API}/versions/{published.id}/items", json=MCQ).json()["error"]["code"] == "version_frozen"
    fac = as_user("fac@a.example.org")
    created = fac.post(url, json=MCQ).json()
    upd = fac.put(f"{API}/items/{created['id']}", json={**MCQ, "difficulty": 3}).json()
    assert upd["revision"] == 2 and upd["status"] == "draft"
    assert fac.put(f"{API}/items/{created['id']}", json={**MCQ, "external_id": "OTHER"}).json()["error"]["code"] == "id_immutable"
    view = bank.learner_view(db.get(Item, __import__("uuid").UUID(created["id"])))
    assert "scoring" not in view and "rubric_id" not in view and "source" not in view

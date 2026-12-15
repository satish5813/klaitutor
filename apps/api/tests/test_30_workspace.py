"""Simpler staff workspace: the six course steps with status and next action; AI setup on screen (encrypted keys,
never returned, live only when ready, no-cost test, sample-draft mode); staff roles."""
from datetime import date
from decimal import Decimal

import httpx
from sqlalchemy import select

from app import aiconfig, gateway
from app.models import AiSetting, AuditLog, Budget, KnowledgeEdge, KnowledgeNode, Outcome, ProviderPrice, SourceDocument
from tests import factory as f
from tests.conftest import as_user

API = "/api/v1"
FAKE_KEY = "test-key-not-real-0042"


def world(db):
    t = f.tenant(db)
    for email, role in (("adm@w.example.org", "admin"), ("co@w.example.org", "coordinator"), ("fac@w.example.org", "faculty")):
        f.user(db, t, email, role)
    o = f.offering(db, t, "WS101")
    from app.models import CourseVersion
    v = CourseVersion(tenant_id=t.id, course_id=o.course_id, number=2, status="draft", label="draft")
    db.add(v)
    db.commit()
    return t, o, v


def test_course_steps_report_progress_and_next_action(db):
    t, o, v = world(db)
    adm = as_user("adm@w.example.org")
    s = adm.get(f"{API}/versions/{v.id}/steps").json()
    assert [x["key"] for x in s["steps"]] == ["structure", "outcomes", "prerequisites", "material", "bank", "review"]
    assert s["steps"][0]["state"] == "todo" and s["next"] == {"key": "structure", "title": "Sources & structure",
                                                               "action": "Upload the course PDF or the saved course page"}
    db.add(SourceDocument(tenant_id=t.id, course_id=o.course_id, kind="handout", filename="h.pdf", content_type="application/pdf",
                          size_bytes=1, sha256="0" * 64, storage_key="k", rights="owned", status="extracted"))
    for i, name in enumerate(("Tables", "Joins")):
        db.add(KnowledgeNode(tenant_id=t.id, version_id=v.id, external_id=f"U1.{i + 1}", kind="concept", name=name, attrs={}))
    db.commit()
    s = adm.get(f"{API}/versions/{v.id}/steps").json()
    assert s["steps"][0]["summary"] == "1 file · 2 topics" and s["next"]["action"] == "Check the topics, then approve the structure"
    assert adm.post(f"{API}/versions/{v.id}/approve-structure").status_code == 200
    db.add(KnowledgeEdge(tenant_id=t.id, version_id=v.id, source_id="U1.1", target_id="U1.2", type="requires", status="approved"))
    db.add(Outcome(tenant_id=t.id, version_id=v.id, kind="CO", code="CO1", text="Join tables", target_btl=3))
    db.commit()
    s = adm.get(f"{API}/versions/{v.id}/steps").json()
    by = {x["key"]: x for x in s["steps"]}
    assert by["structure"]["state"] == "done" and by["prerequisites"]["state"] == "done" and by["prerequisites"]["summary"] == "1 links"
    assert by["outcomes"]["state"] == "todo" and "CO and target BTL required" in by["outcomes"]["next"]
    assert by["material"]["summary"] == "0/2 lessons approved · 2 not started" and by["material"]["next"] == "Build or write lessons for 2 topics"
    assert by["review"]["state"] == "todo" and s["done"] == 2 and s["next"]["key"] == "outcomes"
    pub = adm.get(f"{API}/versions/{o.current_version_id}/steps").json()  # the published demo release
    assert {x["key"]: x for x in pub["steps"]}["review"]["summary"].startswith("Published")
    assert as_user("fac@w.example.org").get(f"{API}/versions/{v.id}/steps").status_code == 200


def test_ai_setup_keys_encrypted_never_returned_and_live_only_when_ready(db, monkeypatch):
    t, _, _ = world(db)
    adm, co = as_user("adm@w.example.org"), as_user("co@w.example.org")
    ai = adm.get(f"{API}/admin/ai").json()
    assert ai["mode"] == "off" and not ai["gemini"]["key_set"] and not ai["live_ready"]
    assert co.put(f"{API}/admin/ai", json={"mode": "fixture"}).status_code == 403
    r = adm.put(f"{API}/admin/ai", json={"gemini_key": FAKE_KEY, "gemini_model": "gemini-test"})
    assert r.status_code == 200 and FAKE_KEY not in r.text and r.json()["gemini"]["key_hint"] == "0042"
    row = db.scalar(select(AiSetting).where(AiSetting.tenant_id == t.id))
    assert FAKE_KEY not in row.gemini_key and aiconfig.get(db, t.id).gemini_key == FAKE_KEY  # stored sealed, readable by the server
    assert FAKE_KEY not in str(list(db.scalars(select(AuditLog.detail).where(AuditLog.tenant_id == t.id))))
    assert FAKE_KEY not in co.get(f"{API}/admin/ai").text

    no = adm.put(f"{API}/admin/ai", json={"mode": "live"}).json()
    assert no["error"]["code"] == "ai_not_ready" and "Price for this model" in no["error"]["message"] and "budget" in no["error"]["message"]
    for unit in ("input_token", "output_token"):
        db.add(ProviderPrice(tenant_id=t.id, provider="gemini", model="gemini-test", unit=unit, paise_per_unit=Decimal("0.01"),
                             effective_from=date(2026, 1, 1), fx_basis="test", source="test"))
    db.add(Budget(tenant_id=t.id, scope="global", cap_paise=1000))
    db.commit()

    seen = {}

    def fake_get(url, headers, timeout):
        seen.update(url=url, key=headers.get("x-goog-api-key"))
        return httpx.Response(200 if headers.get("x-goog-api-key") == FAKE_KEY else 401, request=httpx.Request("GET", url))
    monkeypatch.setattr(aiconfig.httpx, "get", fake_get)
    assert adm.post(f"{API}/admin/ai/test", json={"provider": "gemini"}).json()["ok"] is True
    assert seen["url"].endswith("/models/gemini-test") and ":generateContent" not in seen["url"]  # metadata only, nothing billed
    ok = adm.put(f"{API}/admin/ai", json={"mode": "live"}).json()
    assert ok["mode"] == "live" and all(c["ok"] for c in ok["checks"])
    db.expire_all()  # the API changed the row in its own session
    assert gateway.live_status(db, t.id) == {"mode": "live", "gemini": "configured", "openai_reviewer": "not configured"}

    adm.put(f"{API}/admin/ai", json={"gemini_key": "wrong-key-9999"})
    assert adm.get(f"{API}/admin/ai").json()["last_test"] == {}  # a new key must be tested again
    assert adm.post(f"{API}/admin/ai/test", json={"provider": "gemini"}).json() == {"ok": False, "message": "gemini: the key was refused"}
    adm.put(f"{API}/admin/ai", json={"clear": ["gemini"], "mode": "off"})
    assert adm.get(f"{API}/admin/ai").json()["gemini"]["key_set"] is False


def test_sample_draft_mode_set_on_screen_drives_generation(db):
    t, _, _ = world(db)
    adm = as_user("adm@w.example.org")
    try:
        gateway.generate(db, tenant_id=t.id, template="write", inputs={}, spans=[], purpose="t")
        raise AssertionError("AI is off by default")
    except gateway.AiUnavailable:
        pass
    assert adm.put(f"{API}/admin/ai", json={"mode": "fixture"}).json()["mode"] == "fixture"
    db.expire_all()
    r = gateway.generate(db, tenant_id=t.id, template="write", inputs={"node": "U1.1"}, spans=[], purpose="t")
    assert r.provider == "fixture"


def test_hide_course_from_lists_keeps_it(db):
    _, o, _ = world(db)
    adm = as_user("adm@w.example.org")
    r = adm.post(f"{API}/courses/{o.course_id}/hide", json={"hidden": True})
    assert r.status_code == 200 and r.json()["settings"]["hidden"] is True
    assert as_user("fac@w.example.org").post(f"{API}/courses/{o.course_id}/hide", json={"hidden": False}).status_code == 403
    assert adm.get(f"{API}/courses").json()[0]["settings"]["hidden"] is True  # still listed for pickers; the UI hides it
    assert adm.post(f"{API}/courses/{o.course_id}/hide", json={"hidden": False}).json()["settings"]["hidden"] is False

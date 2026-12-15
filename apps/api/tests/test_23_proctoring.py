"""Step 23 · proctoring adapter: per-test settings, explicit notice and devices, alternatives, capture only inside the exam,
unconfigured provider never protected, human review with appeal, retention, and no automatic penalty."""
import pathlib
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app import proctor
from app.config import settings
from app.models import Attempt, AuditLog, Blueprint, Incident, ProctorEvent
from tests import factory as f
from tests.conftest import as_user
from tests.test_16_diagnostics import world

API = "/api/v1"
WEB = pathlib.Path(__file__).resolve().parents[2] / "web" / "src"


def setup(db, monkeypatch, provider="fixture", **cfg):
    o, v, u = world(db)
    f.user(db, _tenant(db, u), "adm@a.example.org", role="admin")
    f.user(db, _tenant(db, u), "fac@a.example.org", role="faculty")
    db.commit()
    monkeypatch.setattr(settings, "proctor_provider", provider)
    bp = db.scalar(select(Blueprint).where(Blueprint.version_id == v.id, Blueprint.external_id == "MOD-2"))
    adm = as_user("adm@a.example.org")
    r = adm.put(f"{API}/admin/proctoring/tests/{bp.id}", json={"mode": "av", "camera": True, "microphone": False} | cfg)
    assert r.status_code == 200, r.text
    return o, v, u, bp, adm


def _tenant(db, u):
    from app.models import Tenant
    return db.get(Tenant, u["a"].tenant_id)


def begin(cl, o, bp, **kw):
    return cl.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(bp.id)} | kw)


def kinds(db, attempt_id):
    return [e.kind for e in db.scalars(select(ProctorEvent).where(ProctorEvent.attempt_id == attempt_id).order_by(ProctorEvent.at))]


def test_practice_and_lessons_are_never_proctored(db, monkeypatch):
    o, v, _, _, adm = setup(db, monkeypatch)
    prac = db.scalar(select(Blueprint).where(Blueprint.version_id == v.id, Blueprint.external_id == "PRAC-W3.1"))
    bad = adm.put(f"{API}/admin/proctoring/tests/{prac.id}", json={"mode": "events"}).json()
    assert bad["error"]["code"] == "invalid_proctoring"
    assert adm.put(f"{API}/admin/proctoring/tests/{prac.id}", json={"mode": "av"}).json()["error"]["code"] == "invalid_proctoring"
    prac.settings = {"proctoring": {"mode": "av", "camera": True}}  # even a hand-edited row is ignored for practice
    db.commit()
    items = {i["title"]: i for i in as_user("a@a.example.org").get(f"{API}/offerings/{o.id}/assessments").json()["items"]}
    assert items["Joins practice"]["proctoring"]["mode"] == "off" and items["Module 2 test (demo)"]["proctoring"]["mode"] == "av"
    s = begin(as_user("a@a.example.org"), o, prac).json()
    assert "proctoring" not in s
    # the camera is only ever requested on the device checks and inside the exam runners (tests, and the proctored topic exam)
    users = {str(p.relative_to(WEB)) for p in WEB.rglob("*.tsx") if re.search(r"getUserMedia\(\{[^}]*video", p.read_text())}
    assert users <= {"app/exam/device-check/page.tsx", "components/proctor.tsx", "components/exam-guard.tsx"}, users


def test_unconfigured_provider_shows_unavailable_and_never_protected(db, monkeypatch):
    o, _, u, bp, adm = setup(db, monkeypatch, provider=None)
    ov = adm.get(f"{API}/admin/proctoring").json()
    assert ov["provider"]["available"] is False and "No proctoring service" in ov["provider"]["reason"]
    a = as_user("a@a.example.org")
    need = begin(a, o, bp).json()
    assert need["error"]["code"] == "device_check_required" and need["error"]["details"]["proctoring"]["camera"] is True
    s = begin(a, o, bp, notice_accepted=True, devices="granted").json()
    assert s["proctoring"]["protected"] is False and s["proctoring"]["status"] == "unavailable" and "client" not in s["proctoring"]
    assert kinds(db, s["id"]) == ["notice_accepted", "devices_granted", "provider_unavailable"]
    monkeypatch.setattr(settings, "proctor_provider", "http")
    monkeypatch.setattr(settings, "proctor_api_url", "http://127.0.0.1:9")  # nothing listens: still unavailable, never protected
    proctor._health.update(at=0.0, value=None)
    assert adm.get(f"{API}/admin/proctoring").json()["provider"]["available"] is False
    s2 = begin(as_user("b@a.example.org"), o, bp, notice_accepted=True, devices="granted").json()
    assert s2["proctoring"]["protected"] is False


def test_denied_permission_offers_supported_alternative(db, monkeypatch):
    o, _, u, bp, adm = setup(db, monkeypatch)
    a = as_user("a@a.example.org")
    s = begin(a, o, bp, notice_accepted=True, devices="denied").json()
    assert s["proctoring"]["status"] == "alternative" and s["proctoring"]["camera"] is False and s["proctoring"]["protected"] is False
    assert a.post(f"{API}/sessions/{s['id']}/proctor/events", json={"kind": "camera_started"}).json()["error"]["code"] == "not_capturing"
    assert kinds(db, s["id"]) == ["notice_accepted", "alternative_used"]
    adm.put(f"{API}/admin/proctoring/tests/{bp.id}", json={"mode": "av", "camera": True, "alternative": "contact"})
    b = as_user("b@a.example.org")
    r = begin(b, o, bp, notice_accepted=True, devices="none").json()
    assert r["error"]["code"] == "alternative_arranged" and "nothing is counted against you" in r["error"]["message"]
    assert db.scalar(select(func.count()).select_from(Attempt).where(Attempt.user_id == u["b"].id)) == 0
    q = as_user("fac@a.example.org").get(f"{API}/faculty/incidents", params={"offering_id": str(o.id)}).json()
    assert [x["devices"] for x in q["access_requests"]] == ["none"]


def test_capture_stops_on_submit_and_events_never_change_marks(db, monkeypatch):
    o, _, u, bp, _ = setup(db, monkeypatch)
    a = as_user("a@a.example.org")
    s = begin(a, o, bp, notice_accepted=True, devices="granted").json()
    assert s["proctoring"]["protected"] is True and s["proctoring"]["client"] == {"kind": "local_preview", "upload": False}
    a.post(f"{API}/sessions/{s['id']}/proctor/events", json={"kind": "camera_started"})
    for t in ("blur", "focus", "blur", "focus"):
        a.post(f"{API}/sessions/{s['id']}/events", json={"type": t})
    assert a.post(f"{API}/sessions/{s['id']}/proctor/events", json={"kind": "selfie"}).status_code == 422  # only named device events
    done = a.post(f"{API}/sessions/{s['id']}/submit").json()
    assert "client" not in done["proctoring"]
    assert kinds(db, s["id"])[-1] == "provider_stopped"
    assert a.post(f"{API}/sessions/{s['id']}/proctor/events", json={"kind": "camera_stopped"}).json()["error"]["code"] == "not_capturing"
    db.expire_all()
    before = db.get(Attempt, s["id"]).state["result"]
    fac, co = as_user("fac@a.example.org"), as_user("staff@a.example.org")
    q = fac.get(f"{API}/faculty/incidents", params={"offering_id": str(o.id)}).json()
    assert q["attempts"][0]["events"]["tab_hidden"] == 2 and "not evidence of misconduct" in q["note"]
    ev = fac.get(f"{API}/faculty/incidents/attempts/{s['id']}").json()
    assert "ref" not in ev["proctoring"] and [e["kind"] for e in ev["events"]].count("tab_hidden") == 2
    inc = fac.post(f"{API}/faculty/incidents", json={"attempt_id": s["id"], "summary": "Tab hidden twice; please confirm with the learner."}).json()
    assert fac.post(f"{API}/faculty/incidents", json={"attempt_id": s["id"], "summary": "again please"}).json()["error"]["code"] == "incident_exists"
    assert a.get(f"{API}/me/incidents").json()[0]["status"] == "open"
    assert a.post(f"{API}/incidents/{inc['id']}/appeal", json={"text": "I was not asked yet"}).json()["error"]["code"] == "not_appealable"
    fac.put(f"{API}/faculty/incidents/{inc['id']}", json={"status": "follow_up", "note": "Discuss in person."})
    assert fac.put(f"{API}/faculty/incidents/{inc['id']}", json={"status": "no_issue", "note": "x" * 5}).json()["error"]["code"] == "already_decided"
    mine = a.get(f"{API}/me/incidents").json()[0]
    assert mine["decision_note"] == "Discuss in person." and "history" not in mine
    assert as_user("b@a.example.org").post(f"{API}/incidents/{inc['id']}/appeal", json={"text": "not mine at all"}).status_code == 404
    assert a.post(f"{API}/incidents/{inc['id']}/appeal", json={"text": "My sibling opened the door twice."}).json()["status"] == "appealed"
    assert fac.put(f"{API}/faculty/incidents/{inc['id']}/appeal", json={"decision": "upheld", "note": "Agreed."}).status_code == 404  # faculty cannot
    closed = co.put(f"{API}/faculty/incidents/{inc['id']}/appeal", json={"decision": "upheld", "note": "Accepted."}).json()
    assert closed["status"] == "closed" and closed["appeal"]["decision"] == "upheld" and closed["expires_at"]
    db.expire_all()
    assert db.get(Attempt, s["id"]).state["result"] == before  # no automatic or incident-driven change to marks
    acts = set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("incident.%"))))
    assert acts == {"incident.open", "incident.decide", "incident.appeal", "incident.appeal_decide"}


def test_capture_stops_when_time_runs_out(db, monkeypatch):
    o, _, _, bp, _ = setup(db, monkeypatch)
    a = as_user("a@a.example.org")
    s = begin(a, o, bp, notice_accepted=True, devices="granted").json()
    row = db.get(Attempt, s["id"])
    row.state = {**row.state, "deadline": (datetime.now(UTC) - timedelta(minutes=5)).isoformat()}
    db.commit()
    assert a.get(f"{API}/sessions/{s['id']}").json()["status"] == "finished"
    db.expire_all()
    last = db.scalars(select(ProctorEvent).where(ProctorEvent.attempt_id == row.id).order_by(ProctorEvent.at.desc())).first()
    assert (last.kind, last.detail) == ("provider_stopped", {"reason": "auto_submit"})


def test_retention_purge_keeps_what_an_open_case_holds(db, monkeypatch):
    o, _, _, bp, _ = setup(db, monkeypatch)
    ids = []
    for who in ("a", "b"):
        s = begin(as_user(f"{who}@a.example.org"), o, bp, notice_accepted=True, devices="granted").json()
        as_user(f"{who}@a.example.org").post(f"{API}/sessions/{s['id']}/submit")
        ids.append(s["id"])
    fac = as_user("fac@a.example.org")
    held = fac.post(f"{API}/faculty/incidents", json={"attempt_id": ids[0], "summary": "Check the disconnect."}).json()
    fac.put(f"{API}/faculty/incidents/{held['id']}", json={"status": "follow_up", "note": "Talk to the learner."})
    gone = fac.post(f"{API}/faculty/incidents", json={"attempt_id": ids[1], "summary": "Brief tab switch."}).json()
    fac.put(f"{API}/faculty/incidents/{gone['id']}", json={"status": "no_issue", "note": "Fine."})
    assert proctor.purge(db, datetime.now(UTC) + timedelta(days=10)) == {"events": 0, "incidents": 0}
    r = proctor.purge(db, datetime.now(UTC) + timedelta(days=settings.proctor_incident_retention_days + 1))
    assert r["incidents"] == 1 and r["events"] > 0
    assert db.scalar(select(func.count()).select_from(ProctorEvent).where(ProctorEvent.attempt_id == ids[0])) > 0
    assert db.scalar(select(func.count()).select_from(ProctorEvent).where(ProctorEvent.attempt_id == ids[1])) == 0
    assert db.get(Incident, held["id"]) is not None


def test_role_boundaries(db, monkeypatch):
    o, _, _, bp, _ = setup(db, monkeypatch)
    a = as_user("a@a.example.org")
    s = begin(a, o, bp, notice_accepted=True, devices="granted").json()
    assert a.get(f"{API}/admin/proctoring").status_code == 403
    assert as_user("fac@a.example.org").put(f"{API}/admin/proctoring/tests/{bp.id}", json={"mode": "off"}).status_code == 403
    assert as_user("staff@a.example.org").get(f"{API}/admin/proctoring").status_code == 200  # coordinators can read settings
    assert a.get(f"{API}/faculty/incidents", params={"offering_id": str(o.id)}).status_code == 404
    assert a.get(f"{API}/faculty/incidents/attempts/{s['id']}").status_code == 404
    x = as_user("x@b.example.org")
    assert x.get(f"{API}/faculty/incidents/attempts/{s['id']}").status_code == 404
    assert as_user("b@a.example.org").post(f"{API}/sessions/{s['id']}/proctor/events", json={"kind": "camera_started"}).status_code == 404

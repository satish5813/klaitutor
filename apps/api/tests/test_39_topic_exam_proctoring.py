"""Proctored topic exam: course setting by admin, notice first, full screen and screen-share events, the prerequisite check never
proctored, an unconfigured service never reported as protected, people review in Session reviews, no automatic penalty."""
from sqlalchemy import select

from app.config import settings
from app.models import Course, Offering, ProctorEvent, Tenant
from tests import factory as f
from tests.conftest import as_user
from tests.test_38_ladder import API, _run, _setup


def _admin(db, o, monkeypatch, provider=None, **cfg):
    stu_t = db.get(Tenant, o.tenant_id)
    f.user(db, stu_t, "adm@a.example.org", role="admin")
    db.commit()
    monkeypatch.setattr(settings, "proctor_provider", provider)
    adm = as_user("adm@a.example.org")
    course = db.get(Course, db.get(Offering, o.id).course_id)
    r = adm.put(f"{API}/admin/proctoring/courses/{course.id}",
                json={"mode": "av", "camera": True, "microphone": False, "screen": True, "fullscreen": True} | cfg)
    assert r.status_code == 200, r.text
    return adm, course


def _kinds(db, aid):
    return [e.kind for e in db.scalars(select(ProctorEvent).where(ProctorEvent.attempt_id == aid).order_by(ProctorEvent.at))]


def test_topic_exam_is_proctored_and_reviewed_by_people(db, monkeypatch):
    o, topic, pre, _ = _setup(db)
    adm, course = _admin(db, o, monkeypatch)
    assert adm.put(f"{API}/admin/proctoring/courses/{course.id}", json={"mode": "av"}).status_code == 422  # av needs a device or the screen
    assert as_user("fac@a.example.org").put(f"{API}/admin/proctoring/courses/{course.id}", json={"mode": "off"}).status_code == 403
    assert [c["proctoring"]["screen"] for c in adm.get(f"{API}/admin/proctoring").json()["topic_exams"] if c["id"] == str(course.id)] == [True]

    c = as_user("stu@a.example.org")
    ov = c.get(f"{API}/ladder?offering_id={o.id}&node={topic}").json()
    assert ov["proctoring"]["fullscreen"] and ov["proctor_service"]["available"] is False
    start = {"offering_id": str(o.id), "node_id": topic, "kind": "ladder"}
    r = c.post(f"{API}/attempts", json=start)
    assert r.status_code == 409 and r.json()["error"]["code"] == "device_check_required"
    att = c.post(f"{API}/attempts", json=start | {"notice_accepted": True, "devices": "granted"}).json()
    pr = att["proctoring"]
    assert pr["screen"] and pr["fullscreen"] and pr["status"] == "unavailable" and pr["protected"] is False and "ref" not in pr
    for k in ("fullscreen_entered", "screen_started", "screen_not_entire", "fullscreen_exit", "tab_hidden"):
        assert c.post(f"{API}/attempts/{att['id']}/proctor/events", json={"kind": k}).status_code == 200
    assert c.post(f"{API}/attempts/{att['id']}/proctor/events", json={"kind": "looked_away"}).status_code == 422
    res = _run(c, att, {"L2a": [0], "L2b": [0], "L3a": [1], "L3b": [1]})["result"]
    assert res["stopped_at"] == 3  # the levels come from answers only; events change nothing
    assert c.post(f"{API}/attempts/{att['id']}/proctor/events", json={"kind": "tab_hidden"}).status_code == 409
    ks = _kinds(db, att["id"])
    assert ks[:3] == ["notice_accepted", "devices_granted", "provider_unavailable"] and "screen_not_entire" in ks

    chk = c.post(f"{API}/attempts", json=start | {"mode": "prereq"}).json()
    assert chk["proctoring"] is None  # the prerequisite check is study, never proctored

    fc = as_user("fac@a.example.org")
    q = fc.get(f"{API}/faculty/incidents?offering_id={o.id}").json()
    row = next(a for a in q["attempts"] if a["attempt_id"] == att["id"])
    assert row["test"].startswith("Topic exam: ") and row["events"]["fullscreen_exit"] == 1
    assert fc.get(f"{API}/faculty/incidents/attempts/{att['id']}").status_code == 200
    inc = fc.post(f"{API}/faculty/incidents", json={"attempt_id": att["id"], "summary": "Left full screen once; please explain."})
    assert inc.status_code in (200, 201), inc.text
    assert c.get(f"{API}/me/incidents").json()[0]["test"].startswith("Topic exam: ")


def test_contact_alternative_tells_the_teacher(db, monkeypatch):
    o, topic, _, _ = _setup(db)
    _admin(db, o, monkeypatch, alternative="contact")
    c = as_user("stu@a.example.org")
    r = c.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "ladder", "notice_accepted": True, "devices": "denied"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "alternative_arranged"
    reqs = as_user("fac@a.example.org").get(f"{API}/faculty/incidents?offering_id={o.id}").json()["access_requests"]
    assert reqs and reqs[0]["test"].startswith("Topic exam: ") and reqs[0]["devices"] == "denied"

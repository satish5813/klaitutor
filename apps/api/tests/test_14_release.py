"""Step 14 · review queue, decisions, publish (freeze + pin), new cohort on new version, rollback."""
import uuid

from sqlalchemy import select

from app import curriculum
from app.content.seed import seed_content
from app.models import Asset, AuditLog, CourseVersion, Enrollment, Item, Offering, User
from tests import factory as f
from tests.conftest import as_user
from tests.test_05_07_curriculum import SPEC

API = "/api/v1"


def world(db, demo=True):
    t = f.tenant(db)
    o1 = f.offering(db, t, version=False)
    v1 = CourseVersion(tenant_id=t.id, course_id=o1.course_id, number=1, status="draft", is_demo=demo, label="v1")
    db.add(v1)
    db.flush()
    curriculum.import_course_json(db, v1, SPEC)
    seed_content(db, v1)
    o2 = Offering(tenant_id=t.id, external_id="OFF-C1-B", course_id=o1.course_id, title="C1 · new cohort")
    db.add(o2)
    f.user(db, t, "co@a.example.org", "coordinator")
    f.user(db, t, "fac@a.example.org", "faculty")
    f.user(db, t, "aud@a.example.org", "auditor")
    for e in ("s1", "s2", "s3"):
        f.user(db, t, f"{e}@a.example.org")
    db.commit()
    return o1, o2, v1


def asset(db, v, key):
    return db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == key))


def test_pending_or_rejected_required_asset_blocks_release(db):
    o1, _, v1 = world(db)
    co = as_user("co@a.example.org")
    rc = co.get(f"{API}/versions/{v1.id}/release-check").json()
    assert rc["ready"] is True
    assert {"translation_pending"} <= {w["code"] for w in rc["warnings"]}  # Telugu drafts do not block
    assert "po_unconfirmed" in {w["code"] for w in rc["warnings"]}  # demo release: outcome gaps are warnings
    s3 = asset(db, v1, "slide:W3.1:en:03")
    s3.status = "needs_review"
    db.commit()
    r = co.post(f"{API}/versions/{v1.id}/publish", json={"offering_ids": [str(o1.id)]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "release_blocked"
    assert {"asset_needs_review"} == {b["code"] for b in r.json()["error"]["details"]["blockers"]}
    s3.status = "rejected"
    db.commit()
    assert {b["code"] for b in co.get(f"{API}/versions/{v1.id}/release-check").json()["blockers"]} == {"asset_rejected"}
    s3.origin = "authored"  # a leftover from an earlier source, its deck now approved from another source: retired, not a blocker
    db.commit()
    assert co.get(f"{API}/versions/{v1.id}/release-check").json()["ready"] is True


def test_official_release_needs_outcomes_and_unique_questions(db):
    _, _, v1 = world(db, demo=False)
    co = as_user("co@a.example.org")
    codes = {b["code"] for b in co.get(f"{API}/versions/{v1.id}/release-check").json()["blockers"]}
    assert "po_unconfirmed" in codes
    q = db.scalar(select(Item).where(Item.version_id == v1.id, Item.external_id == "Q-F3-1"))
    db.add(Item(tenant_id=q.tenant_id, version_id=v1.id, external_id="Q-F3-1-copy", type=q.type, knowledge_ids=q.knowledge_ids, stem=q.stem,
                scoring=q.scoring, status="draft"))
    db.commit()
    assert "duplicate_question" in {b["code"] for b in co.get(f"{API}/versions/{v1.id}/release-check").json()["blockers"]}


def test_review_queue_decisions_and_diff(db):
    _, _, v1 = world(db)
    fac = as_user("fac@a.example.org")
    queue = fac.get(f"{API}/versions/{v1.id}/review-queue").json()
    te = next(x for x in queue if x["ref"] == "lesson:W3.1:standard:te")
    assert te["required"] is False and te["status"] == "needs_review"
    url = f"{API}/review/asset/{te['id']}"
    assert fac.post(url, json={"decision": "changes"}).json()["error"]["code"] == "comment_required"
    assert fac.post(url, json={"decision": "accept", "revision": 99}).json()["error"]["code"] == "stale_review"
    assert as_user("aud@a.example.org").post(url, json={"decision": "accept"}).status_code == 403
    assert as_user("s1@a.example.org").get(url).status_code == 403
    # an edit creates a revision with a diff, then the reviewer requests changes and finally accepts
    co = as_user("co@a.example.org")
    content = asset(db, v1, "lesson:W3.1:standard:te").content
    co.put(f"{API}/assets/{te['id']}", json={"content": {**content, "title": content["title"] + " (సవరణ)"}})
    d = fac.get(url).json()
    assert d["revision"] == 2 and any(line.startswith("+") and "సవరణ" in line for line in d["diff"])
    assert fac.post(url, json={"decision": "changes", "comment": "Check the Telugu term for JOIN", "revision": 2}).json()["status"] == "needs_review"
    done = fac.post(url, json={"decision": "accept", "revision": 2, "comment": "Reviewed by a Telugu speaker"}).json()
    assert done["status"] == "approved" and [c["decision"] for c in done["comments"]] == ["changes", "accept"]
    item = db.scalar(select(Item).where(Item.version_id == v1.id, Item.external_id == "Q-F3-1"))
    assert fac.post(f"{API}/review/item/{item.id}", json={"decision": "reject", "comment": "ambiguous"}).json()["status"] == "rejected"


def test_publish_freezes_pins_and_new_cohort_uses_new_version(db):
    o1, o2, v1 = world(db)
    co = as_user("co@a.example.org")
    assert as_user("fac@a.example.org").post(f"{API}/versions/{v1.id}/publish", json={}).status_code == 403
    r = co.post(f"{API}/versions/{v1.id}/publish", json={"offering_ids": [str(o1.id)], "label": "Release 1"})
    assert r.status_code == 200, r.text
    assert co.post(f"{API}/versions/{v1.id}/publish", json={}).json()["error"]["code"] == "already_released"
    s1 = db.scalar(select(User).where(User.email == "s1@a.example.org"))
    co.post(f"{API}/admin/enrollments", json={"user_id": str(s1.id), "offering_id": str(o1.id)})
    slide7 = asset(db, v1, "slide:W3.1:en:07")
    # frozen: edits to the published release are refused
    assert co.put(f"{API}/assets/{slide7.id}", json={"content": {**slide7.content, "title": "changed"}}).json()["error"]["code"] == "version_frozen"
    v2 = co.post(f"{API}/courses/{o1.course_id}/versions").json()
    db.expire_all()
    s7v2 = asset(db, db.get(CourseVersion, uuid.UUID(v2["id"])), "slide:W3.1:en:07")
    assert s7v2.status == "approved"
    assert co.put(f"{API}/assets/{s7v2.id}", json={"content": {**s7v2.content, "title": "Fan-out, revised"}}).status_code == 200
    fac = as_user("fac@a.example.org")
    fac.post(f"{API}/review/asset/{s7v2.id}", json={"decision": "accept"})
    tts = asset(db, db.get(CourseVersion, s7v2.version_id), "tts:W3.1:en:07")
    fac.post(f"{API}/review/asset/{tts.id}", json={"decision": "accept"})  # narration went stale with the edit
    r2 = co.post(f"{API}/versions/{v2['id']}/publish", json={"offering_ids": [str(o2.id)]})
    assert r2.status_code == 200, r2.text
    s2 = db.scalar(select(User).where(User.email == "s2@a.example.org"))
    co.post(f"{API}/admin/enrollments", json={"user_id": str(s2.id), "offering_id": str(o2.id)})

    def slide7_title(email, off):
        items = as_user(email).get(f"{API}/nodes/W3.1/assets", params={"offering_id": str(off.id)}).json()["slides"]["items"]
        return items[6]["title"]

    assert slide7_title("s1@a.example.org", o1) == "Fan-out: the silent double count"  # old cohort stays on release 1
    assert slide7_title("s2@a.example.org", o2) == "Fan-out, revised"  # new cohort on release 2
    # moving offering 1 forward does not move already-pinned learners
    co.post(f"{API}/versions/{v2['id']}/rollback", json={"to_version_id": str(v1.id), "offering_ids": [str(o2.id)], "repin": True, "reason": "typo"})
    db.expire_all()
    e2 = db.scalar(select(Enrollment).where(Enrollment.user_id == s2.id))
    assert str(e2.version_id) == str(v1.id) and db.get(Offering, o2.id).current_version_id == v1.id
    assert db.get(CourseVersion, uuid.UUID(v2["id"])).status == "retired"
    hist = co.get(f"{API}/courses/{o1.course_id}/releases").json()["history"]
    assert [h["action"] for h in hist] == ["version.publish", "version.publish", "version.rollback"]
    assert hist[-1]["detail"]["reason"] == "typo" and hist[-1]["detail"]["moved_enrollments"] == 1
    assert co.post(f"{API}/versions/{v1.id}/rollback", json={"to_version_id": str(v1.id), "offering_ids": [str(o1.id)], "reason": "xxx"}).status_code == 409
    assert db.scalar(select(AuditLog).where(AuditLog.action == "version.rollback")) is not None

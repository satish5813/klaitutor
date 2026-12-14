"""Step 15 · study map: one batched read, real counts, readiness reasons, inspector context, viewport, boundaries."""
from datetime import UTC, datetime

from sqlalchemy import event, func, select

from app import curriculum
from app.content.seed import seed_content
from app.db import engine
from app.models import Asset, CourseVersion, Item, KnowledgeNode, KnowledgeState, User
from tests import factory as f
from tests.conftest import as_user
from tests.test_05_07_curriculum import SPEC

API = "/api/v1"


def world(db):
    t = f.tenant(db)
    o = f.offering(db, t)
    v = db.get(CourseVersion, o.current_version_id)
    curriculum.import_course_json(db, v, SPEC)
    seed_content(db, v)
    stu = f.user(db, t, "stu@a.example.org")
    f.enroll(db, stu, o)
    f.user(db, t, "out@a.example.org")
    f.user(db, f.tenant(db, "uni-b"), "stu@b.example.org")
    db.commit()
    return o, v, stu


class Queries:
    def __enter__(self):
        self.n = 0
        event.listen(engine, "before_cursor_execute", self._count)
        return self

    def _count(self, *a):
        self.n += 1

    def __exit__(self, *a):
        event.remove(engine, "before_cursor_execute", self._count)


def test_map_is_one_batched_read_with_real_counts(db):
    o, v, _ = world(db)
    stu = as_user("stu@a.example.org")
    with Queries() as q1:
        m = stu.get(f"{API}/offerings/{o.id}/my-map").json()
    ids = {n["id"]: n for n in m["nodes"]}
    assert m["root"] == SPEC["code"] and {"FG-data-engineering", "M2", "W3.1", "F4"} <= ids.keys()
    assert sum(1 for n in m["nodes"] if n["kind"] in ("concept", "foundation")) == 48
    assert {"requires", "contains"} <= {e["type"] for e in m["edges"]}
    lessons = db.scalar(select(func.count()).select_from(Asset).where(Asset.version_id == v.id, Asset.node_id == "W3.1", Asset.kind == "lesson",
                                                                     Asset.status == "approved"))
    practice = db.scalar(select(func.count()).select_from(Item).where(Item.version_id == v.id, Item.knowledge_ids.contains(["W3.1"]),
                                                                     Item.status == "approved", Item.mode.in_(("practice", "both"))))
    assert ids["W3.1"]["assets"]["lessons"] == lessons == 3 and ids["W3.1"]["assets"]["practice_items"] == practice
    assert ids["W3.1"]["assets"]["slides"] == 10
    assert ids["W12.2"]["assets"] == {"lessons": 0, "slides": 0, "alternatives": 0, "practice_items": 0, "diagnostic_items": 0, "telugu": 0}
    assert ids["W12.2"]["action"]["kind"] == "none"  # nothing invented for concepts without material
    assert m["version"]["is_demo"] is True and m["summary"]["unknown"] == 48
    # more nodes, same number of queries
    for k in range(30):
        db.add(KnowledgeNode(tenant_id=v.tenant_id, version_id=v.id, external_id=f"X{k}", kind="concept", name=f"Extra {k}", parent_external_id="WK3",
                             position=900 + k, attrs={}))
    db.commit()
    with Queries() as q2:
        stu.get(f"{API}/offerings/{o.id}/my-map")
    assert q2.n == q1.n <= 20


def test_readiness_reasons_and_state_invalidation(db):
    o, v, stu_u = world(db)
    stu = as_user("stu@a.example.org")
    m = stu.get(f"{API}/offerings/{o.id}/my-map").json()
    w31 = next(n for n in m["nodes"] if n["id"] == "W3.1")
    assert w31["unmet"] == [] and w31["unassessed"] == ["F4"] and w31["action"]["kind"] == "assess"
    db.add(KnowledgeState(tenant_id=v.tenant_id, user_id=stu_u.id, version_id=v.id, node_id="F4", status="support", evidence_count=3,
                          updated_at=datetime.now(UTC)))
    db.commit()
    m2 = stu.get(f"{API}/offerings/{o.id}/my-map").json()
    w31 = next(n for n in m2["nodes"] if n["id"] == "W3.1")
    assert w31["unmet"] == ["F4"] and w31["action"] == {"kind": "review", "node": "F4", "reason": w31["action"]["reason"]}
    assert "Foreign keys" in w31["action"]["reason"] and "still read" in w31["action"]["reason"]
    assert m2["state_version"] != m["state_version"] and m2["summary"]["support"] == 1
    f4 = next(n for n in m2["nodes"] if n["id"] == "F4")
    assert f4["action"]["kind"] == "alternative"  # support + alternatives available


def test_inspector_context_joins(db):
    o, _, _ = world(db)
    stu = as_user("stu@a.example.org")
    c = stu.get(f"{API}/nodes/W3.1/context", params={"offering_id": str(o.id)}).json()
    assert [p["id"] for p in c["prerequisites"]] == ["F4"]
    assert {"W3.2", "W4.1", "W6.2", "W11.1"} == {d["id"] for d in c["dependents"]}
    assert c["what"].startswith("A join combines") and c["expected_output"]
    assert c["outcomes"]["co"] == "CO2" and c["outcomes"]["po_status"] == "pending faculty review"
    acts = {a["kind"]: a for a in c["actions"]}
    assert acts["learn"]["available"] and acts["practice"]["available"] and acts["assess"]["available"]
    assert not acts["resume"]["available"] and acts["resume"]["reason"]
    assert c["estimated_minutes"] and c["access"]["reading_open"] is True and c["missing"] == []
    empty = stu.get(f"{API}/nodes/W12.2/context", params={"offering_id": str(o.id)}).json()
    assert "notes" in empty["missing"] and all(a["reason"] for a in empty["actions"] if not a["available"])
    assert empty["estimated_minutes"] is None  # unknown, not guessed


def test_viewport_persists_per_learner_and_release(db):
    o, _, _ = world(db)
    stu = as_user("stu@a.example.org")
    vp = {"x": -120.5, "y": 40, "zoom": 0.8}
    body = {"offering_id": str(o.id), "node_id": SPEC["code"], "format": "map", "position": {"viewport": vp}}
    assert stu.put(f"{API}/position", json=body).status_code == 200
    assert stu.get(f"{API}/offerings/{o.id}/my-map").json()["viewport"] == vp


def test_map_boundaries(db):
    o, _, _ = world(db)
    q = {"offering_id": str(o.id)}
    assert as_user("out@a.example.org").get(f"{API}/offerings/{o.id}/my-map").status_code == 404
    assert as_user("stu@b.example.org").get(f"{API}/offerings/{o.id}/my-map").status_code == 404
    assert as_user("stu@a.example.org").get(f"{API}/nodes/NOPE/context", params=q).status_code == 404
    assert as_user("out@a.example.org").get(f"{API}/nodes/W3.1/context", params=q).status_code == 404
    assert db.scalar(select(func.count()).select_from(User)) == 3

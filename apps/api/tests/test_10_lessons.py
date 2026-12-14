"""Step 10 · curated lessons, verification, catalogues, dedupe and access boundaries."""
from sqlalchemy import select

from app import verify
from app.content.demo_lessons import LESSONS, SQL_SETUP
from app.content.seed import seed_content
from app.models import Asset, CourseVersion
from tests import factory as f
from tests.conftest import as_user

API = "/api/v1"


def world(db):
    t = f.tenant(db)
    o = f.offering(db, t)
    v = db.get(CourseVersion, o.current_version_id)
    seed_content(db, v)
    draft = CourseVersion(tenant_id=t.id, course_id=o.course_id, number=2, status="draft", label="v2")
    db.add(draft)
    f.user(db, t, "admin@a.example.org", "admin")
    f.user(db, t, "fac@a.example.org", "faculty")
    f.enroll(db, f.user(db, t, "stu@a.example.org"), o)
    f.user(db, t, "other@a.example.org")  # not enrolled
    t2 = f.tenant(db, "uni-b")
    f.user(db, t2, "admin@b.example.org", "admin")
    db.commit()
    return v, draft


def key(db, v, k):
    return db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == k))


def test_sql_demo_reconciles_two_orders_for_a_none_for_b():
    q = "select c.name, count(o.id) from customers c left join orders o on o.customer_id = c.id group by c.name order by c.name"
    assert verify.sql(SQL_SETUP, q) == [("A", 2), ("B", 0)]
    assert verify.sql(SQL_SETUP, "select count(*) from customers c left join orders o on o.customer_id = c.id") == [(3,)]
    assert verify.sql(SQL_SETUP, "select count(o.id) from customers c left join orders o on o.customer_id = c.id") == [(2,)]


def test_every_curated_numeric_claim_is_checked_by_code(db):
    v, _ = world(db)
    lessons = list(db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.kind == "lesson")))
    assert len(lessons) == len(LESSONS)
    for a in lessons:
        assert a.checks["results"], a.key
        assert a.checks["failed"] == 0, (a.key, a.checks)
    joins = key(db, v, "lesson:W3.1:standard:en")
    claims = {r["claim"]: r["got"] for r in joins.checks["results"]}
    assert claims["3 joined rows"] == 3 and claims["2 real orders"] == 2
    assert claims["two orders for A"] == 2 and claims["none for B"] == 0


def test_noncoding_topic_and_full_lesson_structure(db):
    v, _ = world(db)
    funnel = key(db, v, "lesson:W7.2:standard:en").content
    assert "sql" not in {c["kind"] for c in funnel["checks"]}  # a KPI topic, checked with arithmetic only
    for field in ("what", "why", "where_used", "target", "prerequisites", "analogy", "worked_example", "failure_mode", "industry_task",
                  "hints", "independent_application", "solution", "recap", "source_refs"):
        assert funnel.get(field), field
    # English and Telugu variants aligned by concept id; three independently editable levels for joins
    assert key(db, v, "lesson:W7.2:standard:te").node_id == "W7.2"
    assert {key(db, v, f"lesson:W3.1:{lv}:en").level for lv in ("foundation", "standard", "advanced")} == {"foundation", "standard", "advanced"}
    assert key(db, v, "lesson:W3.1:standard:te").status == "needs_review"  # Telugu draft awaits local-language review


def test_wrong_claim_is_caught_and_unsafe_checks_fail_closed():
    bad = verify.run_checks([{"kind": "expr", "expr": "30 / 400 * 100", "expect": 25, "claim": "paid 25% (wrong denominator)"},
                             {"kind": "sql", "setup": SQL_SETUP, "query": "drop table orders", "expect": 0},
                             {"kind": "sql", "setup": SQL_SETUP, "query": "select 1; delete from orders", "expect": 1},
                             {"kind": "expr", "expr": "__import__('os').system('true')", "expect": 0}])
    assert bad["passed"] == 0 and bad["failed"] == 4


def test_lesson_api_staff_learner_and_tenant_boundaries(db):
    v, _ = world(db)
    en = key(db, v, "lesson:W3.1:standard:en")
    te = key(db, v, "lesson:W3.1:standard:te")
    stu = as_user("stu@a.example.org")
    r = stu.get(f"{API}/lessons/{en.id}")
    assert r.status_code == 200 and "checks" not in r.json()
    assert all(x["status"] == "approved" for x in r.json()["variants"])
    assert stu.get(f"{API}/lessons/{te.id}").status_code == 404  # unreviewed draft hidden from learners
    assert stu.get(f"{API}/versions/{v.id}/assets").status_code == 403
    assert stu.post(f"{API}/assets/{en.id}/verify").status_code == 403
    assert as_user("other@a.example.org").get(f"{API}/lessons/{en.id}").status_code == 404
    assert as_user("admin@b.example.org").get(f"{API}/lessons/{en.id}").status_code == 404
    adm = as_user("admin@a.example.org")
    assert adm.get(f"{API}/lessons/{te.id}").json()["checks"]["failed"] == 0
    listing = adm.get(f"{API}/versions/{v.id}/assets", params={"kind": "lesson"}).json()
    assert len(listing) == len(LESSONS) and "content" not in listing[0]
    assert adm.post(f"{API}/assets/{en.id}/verify").json()["failed"] == 0
    assert adm.get(f"{API}/assets/{en.id}/versions").json()[0]["number"] == 1


def test_catalogues_and_variation_plan(db):
    v, _ = world(db)
    adm = as_user("admin@a.example.org")
    cat = adm.get(f"{API}/versions/{v.id}/catalogue", params={"node": "W3.1"}).json()
    assert {"M-JOIN-FANOUT", "M-JOIN-INNER-DROP"} <= {m["id"] for m in cat["misconceptions"]}
    assert {"row_simulation", "flashcards", "case", "story"} <= {a["method"] for a in cat["alternatives"]}
    plan = adm.get(f"{API}/versions/{v.id}/nodes/W3.1/variations").json()
    assert plan["count"] == 100 and plan["existing"] >= 1
    combos = {(x["context"], x["level"], x["method"]) for x in plan["variations"]}
    assert len(combos) == 100  # distinct
    assert adm.get(f"{API}/versions/{v.id}/nodes/W3.1/variations", params={"cap": 500}).json()["count"] == 100


def test_create_asset_dedupes_paraphrases_and_respects_frozen_release(db):
    v, draft = world(db)
    adm = as_user("admin@a.example.org")
    body = {"node_id": "W3.1", "kind": "alternative", "method": "story", "content": {
        "title": "The missing welcome-back list", "text": "Priya ran an INNER JOIN to find customers to email. Customer B, who never "
        "ordered, was exactly who marketing wanted and B was missing. Switching to LEFT JOIN with WHERE o.id IS NULL found B."}}
    assert adm.post(f"{API}/versions/{v.id}/assets", json=body).json()["error"]["code"] == "version_frozen"
    r = adm.post(f"{API}/versions/{draft.id}/assets", json=body)
    assert r.status_code == 201
    para = {**body, "content": {**body["content"], "text": body["content"]["text"].replace("Priya", "Ravi")}}
    dup = adm.post(f"{API}/versions/{draft.id}/assets", json=para)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_paraphrase"
    assert adm.post(f"{API}/versions/{draft.id}/assets", json={**para, "allow_similar": True}).status_code == 201
    other = {**body, "content": {"title": "Hospital beds", "text": "Wards table and admissions table; count empty wards with LEFT JOIN."}}
    assert adm.post(f"{API}/versions/{draft.id}/assets", json=other).status_code == 201
    assert adm.post(f"{API}/versions/{draft.id}/assets", json={**other, "kind": "video"}).status_code == 422
    assert as_user("stu@a.example.org").post(f"{API}/versions/{draft.id}/assets", json=other).status_code == 403
    # a manual edit with a wrong number is caught by the verifier
    ex = {"node_id": "W7.2", "kind": "lesson", "content": {"title": "Wrong", "checks": [
        {"kind": "expr", "expr": "30 / 400 * 100", "expect": 25, "claim": "paid 25%"}]}}
    assert adm.post(f"{API}/versions/{draft.id}/assets", json=ex).json()["checks"]["failed"] == 1

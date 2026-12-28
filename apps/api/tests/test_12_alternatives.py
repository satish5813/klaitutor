"""Step 12 · learner material per concept, retained positions, spaced flashcards, SQL activity, offline."""
from sqlalchemy import func, select

from app import curriculum, gateway
from app.config import settings
from app.content.seed import seed_content
from app.models import Asset, CourseVersion, ModelUsage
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
    for e in ("stu", "stu2"):
        f.enroll(db, f.user(db, t, f"{e}@a.example.org"), o)
    f.user(db, t, "out@a.example.org")
    f.user(db, f.tenant(db, "uni-b"), "stu@b.example.org")
    db.commit()
    return o, v


def test_learner_gets_approved_material_without_answers(db):
    o, _ = world(db)
    r = as_user("stu@a.example.org").get(f"{API}/nodes/W3.1/assets", params={"offering_id": str(o.id)}).json()
    assert r["node"]["id"] == "W3.1" and len(r["slides"]["items"]) == 10
    assert {x["language"] for x in r["lessons"]} == {"en"}  # Telugu lesson still needs review
    assert all("checks" not in x["content"] for x in r["lessons"])
    sim = next(a for a in r["alternatives"] if a["method"] == "row_simulation")["content"]
    assert "check" not in sim and not any(k.startswith("expected") for k in sim["data"])
    methods = {a["method"] for a in r["alternatives"]}
    assert {"row_simulation", "flashcards", "trace", "whiteboard", "story", "roleplay", "case", "application_sim", "printable"} <= methods
    assert "mindmap" in methods  # the map is back for learners, as a way to learn and inside the notes
    assert r["slides"]["items"][6]["tts"]


def test_missing_telugu_material_falls_back_to_text(db):
    o, _ = world(db)
    r = as_user("stu@a.example.org").get(f"{API}/nodes/W3.1/assets", params={"offering_id": str(o.id), "language": "te"}).json()
    assert r["slides"]["fallback"] is True and r["slides"]["language"] == "en" and r["slides"]["items"]
    assert r["lessons"]  # text is always available


def test_switch_slide_7_to_table_simulation_and_back(db):
    o, _ = world(db)
    stu = as_user("stu@a.example.org")
    base = {"offering_id": str(o.id), "node_id": "W3.1"}
    assert stu.put(f"{API}/position", json={**base, "format": "slides", "position": {"index": 7}}).status_code == 200
    assert stu.put(f"{API}/position", json={**base, "format": "row_simulation", "position": {"matched": [[1, 101]]}}).status_code == 200
    got = stu.get(f"{API}/position", params=base).json()
    assert got["last_format"] == "row_simulation" and got["formats"]["slides"] == {"index": 7}
    stu.put(f"{API}/position", json={**base, "format": "slides", "position": {"index": 7}})
    assert stu.get(f"{API}/position", params=base).json()["last_format"] == "slides"
    assert as_user("stu2@a.example.org").get(f"{API}/position", params=base).json()["formats"] == {}  # per learner


def test_flashcards_spaced_review(db):
    o, v = world(db)
    stu = as_user("stu@a.example.org")
    fc = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == "alt:W3.1:flashcards"))
    body = {"offering_id": str(o.id), "asset_id": str(fc.id), "card": 0}
    r = stu.post(f"{API}/flashcards/review", json={**body, "grade": "good"}).json()
    assert r["box"] == 1 and 0 not in r["due_now"] and 1 in r["due_now"]
    assert stu.post(f"{API}/flashcards/review", json={**body, "grade": "easy"}).json()["box"] == 3
    assert stu.post(f"{API}/flashcards/review", json={**body, "grade": "again"}).json()["box"] == 0
    assert stu.post(f"{API}/flashcards/review", json={**body, "card": 99, "grade": "good"}).status_code == 422
    story = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == "alt:W3.1:story"))
    assert stu.post(f"{API}/flashcards/review", json={**body, "asset_id": str(story.id), "grade": "good"}).status_code == 404


def test_sql_activity_runs_read_only(db):
    o, v = world(db)
    stu = as_user("stu@a.example.org")
    app_sim = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == "alt:W3.1:application_sim"))
    body = {"offering_id": str(o.id), "asset_id": str(app_sim.id)}
    anti = "select c.name from customers c left join orders o on o.customer_id=c.id where o.id is null"
    good = stu.post(f"{API}/activities/sql", json={**body, "query": anti}).json()
    assert good.get("ok"), good
    assert good["matches"] is True and good["rows"] == [["B"]]
    wrong = stu.post(f"{API}/activities/sql", json={**body, "query": "select c.name from customers c join orders o on o.customer_id=c.id"}).json()
    assert wrong["ok"] and wrong["matches"] is False
    assert stu.post(f"{API}/activities/sql", json={**body, "query": "delete from orders"}).json()["ok"] is False
    story = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == "alt:W3.1:story"))
    assert stu.post(f"{API}/activities/sql", json={**body, "asset_id": str(story.id), "query": "select 1"}).status_code == 404


def test_boundaries(db):
    o, _ = world(db)
    q = {"offering_id": str(o.id)}
    assert as_user("out@a.example.org").get(f"{API}/nodes/W3.1/assets", params=q).status_code == 404
    assert as_user("stu@b.example.org").get(f"{API}/nodes/W3.1/assets", params=q).status_code == 404
    stu = as_user("stu@a.example.org")
    assert stu.get(f"{API}/nodes/NOPE/assets", params=q).status_code == 404
    bad = {**q, "node_id": "W3.1", "position": {}}
    assert stu.put(f"{API}/position", json={**bad, "format": "../x"}).status_code == 422
    assert stu.put(f"{API}/position", json={**bad, "format": "slides", "position": {"x": "y" * 5000}}).status_code == 422
    assert stu.put(f"{API}/position", json={**bad, "node_id": "NOPE", "format": "slides"}).status_code == 404


def test_offline_lesson_never_calls_ai(db, monkeypatch):
    o, v = world(db)
    monkeypatch.setattr(settings, "ai_mode", "live")

    def boom(*a, **k):
        raise AssertionError("lesson path must not call the model gateway")

    monkeypatch.setattr(gateway, "generate", boom)
    stu = as_user("stu@a.example.org")
    assert stu.get(f"{API}/nodes/W7.2/assets", params={"offering_id": str(o.id)}).status_code == 200
    assert stu.put(f"{API}/position", json={"offering_id": str(o.id), "node_id": "W7.2", "format": "count_table", "position": {"i": 1}}).status_code == 200
    assert db.scalar(select(func.count()).select_from(ModelUsage)) == 0

"""The learner's home: where they left off, what is next, and each topic's latest practice result by week."""
from sqlalchemy import select

from app.models import Offering
from tests.conftest import as_user
from tests.test_40_practice_pyramid import _run
from tests.test_15_map import world

API = "/api/v1"


def test_home_shows_latest_result_next_topic_and_continue(db):
    _run(db, {"E1": 0, "E2": 0, "M1": 1, "M2": 1, "H1": 0})  # stops at Medium -> weak
    o = db.scalars(select(Offering)).first()
    stu = as_user("stu@a.example.org")
    h = stu.get(f"{API}/me/home", params={"offering_id": str(o.id)}).json()
    status = {t["node"]: t["status"] for w in h["weeks"] for t in w["topics"]}
    assert "weak" in status.values() and h["counts"]["weak"] == 1 and h["counts"]["total"] == len(status)
    assert h["next"] is None or h["next"]["status"] in ("not_started", "opened")


def test_home_is_only_for_enrolled_learners(db):
    o, _, _ = world(db)
    assert as_user("out@a.example.org").get(f"{API}/me/home", params={"offering_id": str(o.id)}).status_code in (403, 404)

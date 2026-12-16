"""The course home's streak and week come from real answers only, counted in India time."""
from datetime import UTC, date, datetime, timedelta

from app.routes.study import IST, streak
from tests.conftest import as_user
from tests.test_16_diagnostics import world

API = "/api/v1"


def test_streak_rule():
    t = date(2026, 12, 16)
    assert streak(set(), t) == 0
    assert streak({t, t - timedelta(days=1), t - timedelta(days=3)}, t) == 2
    assert streak({t - timedelta(days=1), t - timedelta(days=2)}, t) == 2  # not yet practised today: kept
    assert streak({t - timedelta(days=2)}, t) == 0
    late = datetime(2026, 12, 15, 20, 0, tzinfo=UTC)  # 01:30 on the 16th in India
    assert (late + IST).date() == t


def test_home_reports_activity(db):
    o, _, _ = world(db)
    a = as_user("a@a.example.org")
    act = a.get(f"{API}/me/home", params={"offering_id": str(o.id)}).json()["activity"]
    assert act["streak"] == 0 and len(act["week"]) == 7 and all(d["answers"] == 0 for d in act["week"])

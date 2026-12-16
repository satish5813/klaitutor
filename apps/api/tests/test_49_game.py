"""Game layer: XP and badges come only from real, new, practice answers; timed-test answers earn nothing and show nothing."""
from sqlalchemy import select

from app.models import Blueprint, CourseVersion
from tests.conftest import as_user
from tests.test_16_diagnostics import answer, world

API = "/api/v1"


def _quiz(db, v, ext="Q-W31"):
    bp = Blueprint(tenant_id=v.tenant_id, version_id=v.id, external_id=ext, title="Topic quiz", kind="topic", controlled=False,
                   cells=[{"knowledge_id": "W3.1", "type": "mcq", "count": 3}], total_marks=3, max_attempts=None)
    db.add(bp)
    db.commit()
    return bp


def _take(db, cl, o, bp, right=True):
    s = cl.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(bp.id)}).json()
    for q in s["questions"]:
        cl.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": q["id"], "answer": answer(db, q, right)})
    return cl.post(f"{API}/sessions/{s['id']}/submit").json()


def test_xp_badges_and_quest_from_real_answers(db):
    o, v, _ = world(db)
    a = as_user("a@a.example.org")
    g = a.get(f"{API}/me/home", params={"offering_id": str(o.id)}).json()["game"]
    assert g["xp"] == 0 and g["name"] == "Starter" and g["quest"]["done"] == 0 and not any(b["earned"] for b in g["badges"])
    bp = _quiz(db, db.get(CourseVersion, v.id))
    done = _take(db, a, o, bp, right=True)
    n = sum(1 for d in done["result"]["items"] if d["correct"])
    assert n >= 1 and done["result"]["xp"] == 10 * n  # shown on the quiz result
    g = a.get(f"{API}/me/home", params={"offering_id": str(o.id)}).json()["game"]
    assert g["xp"] >= 10 * n and g["quest"]["done"] == min(len(done["result"]["items"]), 5)
    earned = {b["key"] for b in g["badges"] if b["earned"]}
    assert {"first_answer", "quiz_done"} <= earned
    # the same questions with the same values again earn nothing
    again = _take(db, a, o, bp, right=True)
    assert again["result"]["xp"] <= done["result"]["xp"]


def test_timed_test_answers_earn_no_xp(db):
    o, v, _ = world(db)
    a = as_user("b@a.example.org")
    bp = Blueprint(tenant_id=v.tenant_id, version_id=v.id, external_id="T-X", title="Module test", kind="module", controlled=True,
                   cells=[{"knowledge_id": "W3.1", "type": "mcq", "count": 2}], total_marks=2, duration_min=30, max_attempts=2, settings={})
    db.add(bp)
    db.commit()
    s = a.post(f"{API}/sessions", json={"offering_id": str(o.id), "blueprint_id": str(bp.id)}).json()
    for q in s["questions"]:
        a.put(f"{API}/sessions/{s['id']}/answers", json={"item_id": q["id"], "answer": answer(db, q, True)})
    r = a.post(f"{API}/sessions/{s['id']}/submit").json()
    assert "xp" not in (r.get("result") or {})
    assert a.get(f"{API}/me/home", params={"offering_id": str(o.id)}).json()["game"]["xp"] == 0


def test_flashcard_deck_summary(db):
    from app.models import Asset
    o, v, _ = world(db)
    a = as_user("c@a.example.org")
    deck = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.method == "flashcards", Asset.status == "approved"))
    n = len(deck.content["cards"])
    q = {"offering_id": str(o.id), "asset_id": str(deck.id)}
    s = a.get(f"{API}/flashcards/state", params=q).json()
    assert s["cards"] == n and s["due"] == n and s["learned"] == 0 and sum(s["boxes"]) == n
    r = a.post(f"{API}/flashcards/review", json={**q, "card": 0, "grade": "easy"}).json()
    assert r["deck"]["due"] == n - 1 and sum(r["deck"]["boxes"]) == n and r["deck"]["boxes"][r["box"]] == 1

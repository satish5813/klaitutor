"""Hand-written topic material and the staged topic quiz with its prerequisite gap report."""
import uuid

from app import authored, gaps
from app.config import settings
from app.models import CourseVersion
from tests.test_08_09_generation import setup

API = "/api/v1"


def _q(difficulty: int, text: str, needs: list[str]) -> dict:
    return {"btl": 2, "difficulty": difficulty, "dimension": "application", "stem": {"text": text, "options": ["right", "wrong"]},
            "scoring": {"key": [0], "solution": "The first option.", "needs": needs, "why_wrong": {"1": "Not this one."}}}


def test_authored_material_is_kept_and_quiz_names_prerequisite_gaps(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    c, _, vid, _ = setup(db)
    other = next(t["id"] for t in c.get(f"{API}/versions/{vid}/topic-board").json()["topics"] if t["id"] != "W3.1")
    v = db.get(CourseVersion, uuid.UUID(vid))
    data = {"node": "W3.1", "written_by": "test author", "lesson": {"title": "Joins", "what": "w", "target": "t"},
            "mindmap": {"central": "Joins", "branches": [{"label": "What", "points": ["p"]}]},
            "slides": [{"title": "Recap", "layoutId": "recap", "blocks": ["b"], "speakerNotes": "n"}],
            "questions": [_q(1, "Easy one", []), _q(3, "Medium one", []), _q(4, "Hard one", [other])]}
    out = authored.load(db, v, data)
    db.commit()
    assert out["problems"] == [] and len(out["questions"]) == 3 and out["slides"] == 1

    c.post(f"{API}/builds", json={"version_id": vid, "node_ids": ["W3.1"], "formats": ["lesson", "mindmap"]})  # must not replace it
    d = c.get(f"{API}/versions/{vid}/topics/W3.1").json()
    assert d["notes"]["origin"] == "authored" and d["notes"]["content"]["written_by"] == "test author"
    assert d["mindmap"]["origin"] == "authored"
    mine = [it for it in d["quiz"] if it["stem"]["text"].endswith(" one")]
    assert [it["stage"] for it in mine] == ["easy", "medium", "hard"] and mine[2]["needs"][0]["node"] == other

    ids = {it["stem"]["text"]: it["id"] for it in mine}
    r = c.post(f"{API}/versions/{vid}/topics/W3.1/quiz-check", json={"answers": {ids["Easy one"]: 0, ids["Medium one"]: 0, ids["Hard one"]: 1}}).json()
    assert r["correct"][ids["Hard one"]] is False and r["report"]["verdict"] == "prerequisites" and r["report"]["gaps"][0]["node"] == other

    bad = authored.load(db, v, {**data, "questions": [_q(4, "Hard two", ["NOT-A-TOPIC"])]})
    assert bad["problems"][0]["problems"][0]["code"] == "unknown_prerequisite"
    db.rollback()


def test_gap_report_rules():
    names = {"P1": "Hypothesis tests"}
    base = [{"difficulty": 1, "correct": True}, {"difficulty": 2, "correct": True}, {"difficulty": 3, "correct": True}]
    assert gaps.report([*base, {"difficulty": 4, "correct": True, "needs": ["P1"]}], names)["verdict"] == "ready"
    r = gaps.report([*base, {"difficulty": 5, "correct": False, "needs": ["P1"]}], names)
    assert r["verdict"] == "prerequisites" and r["gaps"] == [{"node": "P1", "name": "Hypothesis tests", "missed": 1}]
    assert gaps.report([*base, {"difficulty": 4, "correct": False}], names)["verdict"] == "practice"
    assert gaps.report([{"difficulty": 1, "correct": False}, {"difficulty": 2, "correct": False}], names)["verdict"] == "core"
    assert gaps.report([], names)["verdict"] == "not_started"

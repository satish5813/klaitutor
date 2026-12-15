"""Topic board: per-topic progress cards and the topic preview popup."""
from app.config import settings
from tests.conftest import as_user
from tests.test_08_09_generation import setup

API = "/api/v1"


def test_topic_board_counts_parts_and_detail_shows_material(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    c, _, vid, _ = setup(db)
    b = c.get(f"{API}/versions/{vid}/topic-board").json()
    assert b["done"] == 0 and b["percent"] == 0 and b["total"] == 4 * len(b["topics"])
    w31 = next(t for t in b["topics"] if t["id"] == "W3.1")
    assert w31["parts"] == {"notes": "missing", "slides": "missing", "mindmap": "missing", "quiz": "missing"} and w31["group"]

    c.post(f"{API}/builds", json={"version_id": vid, "node_ids": ["W3.1"], "formats": ["lesson", "slides", "mindmap"]})
    c.post(f"{API}/versions/{vid}/items/generate", json={"knowledge_id": "W3.1", "count": 2})
    b = c.get(f"{API}/versions/{vid}/topic-board").json()
    w31 = next(t for t in b["topics"] if t["id"] == "W3.1")
    assert w31["done"] == 4 and b["count"]["notes"] >= 1 and b["percent"] > 0, w31

    d = c.get(f"{API}/versions/{vid}/topics/W3.1").json()
    assert d["notes"]["content"] and d["mindmap"]["content"] and d["slides"] and d["slides"][0]["elements"] and d["quiz"]
    assert "key" in d["quiz"][0]  # staff see answers
    assert as_user("s@a.example.org").get(f"{API}/versions/{vid}/topic-board").status_code == 403
    assert c.get(f"{API}/versions/{vid}/topics/NOPE").status_code == 404


def test_lesson_steps_join_bare_numbers_and_keep_visuals():
    from types import SimpleNamespace

    from app.builds import _steps, lesson_from_draft
    assert _steps("Setup:\n1.\nDefine the groups.\n2. Set the power to 80%.") == [
        {"say": "Setup:"}, {"say": "Define the groups."}, {"say": "Set the power to 80%."}]
    node = SimpleNamespace(name="A/B tests")
    extras = {"key_terms": [{"term": "MDE", "meaning": "smallest lift worth acting on"}], "tables": [],
              "diagrams": [{"kind": "flow", "title": "Test", "nodes": [{"label": "Split"}, {"label": "Measure"}]}]}
    out = lesson_from_draft(node, [{"name": "what", "text": "A controlled test.", "citations": []}], [], extras)
    assert out["key_terms"][0]["term"] == "MDE" and out["diagrams"][0]["kind"] == "flow" and "tables" not in out

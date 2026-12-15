"""Topic practice as a pyramid: easy, then medium, then hard; it stops at the first stage under two thirds right and reports why."""
from sqlalchemy import select

from app.models import Item, KnowledgeEdge, KnowledgeNode
from tests.conftest import as_user
from tests.test_15_map import world

API = "/api/v1"


def _mcq(v, ext, node, difficulty):
    return Item(tenant_id=v.tenant_id, version_id=v.id, external_id=ext, type="mcq", knowledge_ids=[node], btl=2, difficulty=difficulty,
                status="approved", mode="both", stem={"text": f"Question {ext}", "options": ["right", "wrong"]}, scoring={"key": [0], "solution": "The first."})


def _run(db, answers: dict[str, int]):
    o, v, _ = world(db)
    concepts = [n.external_id for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept"))]
    topic, pre = concepts[-1], concepts[0]
    for it in db.scalars(select(Item).where(Item.version_id == v.id)):
        it.status = "rejected"
    db.add(KnowledgeEdge(tenant_id=v.tenant_id, version_id=v.id, source_id=pre, target_id=topic, type="requires", status="approved", evidence="test"))
    db.add_all([_mcq(v, "E1", topic, 1), _mcq(v, "E2", topic, 2), _mcq(v, "M1", topic, 3), _mcq(v, "M2", topic, 3), _mcq(v, "H1", topic, 5)])
    db.commit()
    stu = as_user("stu@a.example.org")
    a = stu.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "practice", "override": True}).json()
    seen = []
    while a.get("question"):
        q = a["question"]
        seen.append(q["external_id"])
        a = stu.post(f"{API}/attempts/{a['id']}/responses", json={"item_id": q["id"], "answer": {"value": [answers[q["external_id"]]]}}).json()
    r = stu.post(f"{API}/attempts/{a['id']}/finish").json()
    return seen, r["result"]["report"], pre


def test_practice_climbs_easy_medium_hard_when_each_stage_passes(db):
    seen, rep, _ = _run(db, {"E1": 0, "E2": 0, "M1": 0, "M2": 0, "H1": 0})
    assert [s[0] for s in seen] == ["E", "E", "M", "M", "H"] and rep["verdict"] == "ready" and rep["stopped_at"] is None


def test_practice_stops_at_the_failing_stage_and_names_the_prerequisites(db):
    seen, rep, pre = _run(db, {"E1": 0, "E2": 0, "M1": 1, "M2": 1, "H1": 0})
    assert "H1" not in seen and rep["stopped_at"] == "medium" and rep["message"].startswith("Stopped at the medium questions")
    assert rep["verdict"] == "prerequisites" and pre in [g["node"] for g in rep["gaps"]]

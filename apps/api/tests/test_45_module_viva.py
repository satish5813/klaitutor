"""A module viva: one interview across every concept in a module that has viva questions, in course order."""
from sqlalchemy import select

from app.models import KnowledgeNode
from tests.conftest import as_user
from tests.test_16_diagnostics import world
from tests.test_22_viva import DEF_OK, say, start


def _module_of(db, vid, node: str) -> KnowledgeNode:
    n = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.external_id == node))
    while n.kind != "module":
        n = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.external_id == n.parent_external_id))
    return n


def test_module_viva_covers_the_module_concepts(db):
    o, _, _ = world(db)
    a = as_user("a@a.example.org")
    m = _module_of(db, o.current_version_id, "W3.1")
    s = start(a, o, node_id=m.external_id).json()
    assert s["title"] == f"Module viva: {m.name}" and s["kind"] == "practice"
    assert "W3.1" in [n["id"] for n in s["nodes"]] and s["current"]["level"] == "definition"
    first = s["current"]["node"]
    s2 = say(a, s, DEF_OK if first == "W3.1" else "pass")
    assert s2["status"] == "in_progress"
    again = start(a, o, node_id=m.external_id).json()
    assert again["id"] == s["id"]  # an open module viva resumes instead of starting twice
    listed = a.get(f"/api/v1/offerings/{o.id}/viva").json()
    assert listed["sessions"][0]["title"] == s["title"]
    assert all(x["topics"] >= 2 for x in listed["modules"])  # a module is offered only with two or more concepts ready

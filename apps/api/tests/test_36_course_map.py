"""Course map: syllabus by CO and week, prerequisites only with course-page evidence, extra topics folded, a student view."""
import pytest
from sqlalchemy import select

from app import coursemap
from app.models import AuditLog, KnowledgeEdge, KnowledgeNode
from tests.conftest import as_user
from tests.test_15_map import world

API = "/api/v1"


def test_apply_replaces_links_folds_extras_and_students_see_the_map(db):
    o, v, _ = world(db)
    nodes = list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id).order_by(KnowledgeNode.position)))
    a, b, extra = [n.external_id for n in nodes if n.kind == "concept"][:3]
    week = next(n.external_id for n in nodes if n.kind == "week")
    spec = {"source": "test page", "weeks": {week: {"syllabus": "M1: first line · second line", "practical": "Lab one", "milestone": "Hand in one"}},
            "topics": {a: {"sections": ["1.1 Opening"]}}, "fold": {extra: {"into": a, "why": "taught inside section 1.1"}},
            "prerequisites": [{"from": a, "to": b, "why": "b uses a", "evidence": "Section 1.2: \"Recap of a\""}]}
    v.status = "draft"

    with pytest.raises(ValueError, match="no evidence"):
        coursemap.apply(db, v, {**spec, "prerequisites": [{"from": a, "to": b, "why": "x", "evidence": " "}]})
    with pytest.raises(ValueError, match="cycle"):
        coursemap.apply(db, v, {**spec, "prerequisites": [*spec["prerequisites"], {"from": b, "to": a, "why": "x", "evidence": "y"}]})

    out = coursemap.apply(db, v, spec)
    db.commit()
    assert out["folded"] == [extra] and out["links_after"] == 1 and out["links_before"] > 0
    assert db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.external_id == extra)) is None
    assert [(e.source_id, e.target_id, e.status) for e in db.scalars(select(KnowledgeEdge).where(
        KnowledgeEdge.version_id == v.id, KnowledgeEdge.type == "requires"))] == [(a, b, "approved")]
    undo = db.scalar(select(AuditLog).where(AuditLog.action == "coursemap.apply")).detail["undo"]
    assert undo["folded"][0]["id"] == extra and len(undo["links"]) == out["links_before"]

    m = as_user("stu@a.example.org").get(f"{API}/offerings/{o.id}/syllabus-map").json()
    w = next(w for mod in m["modules"] for w in mod["weeks"] if w["id"] == week)
    assert w["syllabus"] == "M1: first line · second line" and w["practical"] == "Lab one"
    tb = next(t for mod in m["modules"] for w in mod["weeks"] for t in w["topics"] if t["id"] == b)
    assert tb["direct"] == [{"id": a, "why": "b uses a | Section 1.2: \"Recap of a\""}] and m["evidence_missing"] == 0
    ta = next(t for mod in m["modules"] for w in mod["weeks"] for t in w["topics"] if t["id"] == a)
    assert ta["sections"] == ["1.1 Opening"] and ta["used_by"] == [b] and ta["covers"][0]["why"] == "taught inside section 1.1"
    assert "answer" not in str(m).lower()
    assert as_user("out@a.example.org").get(f"{API}/offerings/{o.id}/syllabus-map").status_code in (403, 404)
    assert as_user("stu@a.example.org").get(f"{API}/versions/{v.id}/course-map").status_code == 403

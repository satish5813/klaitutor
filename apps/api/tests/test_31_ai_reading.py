"""AI reading of the handout (proposals only, applied by an admin), BTL-aware and prerequisite material, mind maps,
and the cost meter before and after every AI action."""
import json
from decimal import Decimal

from sqlalchemy import select

from app import gateway
from app.config import settings
from app.models import Asset, Budget, KnowledgeEdge, KnowledgeNode, ModelUsage, Outcome, OutcomeLink
from tests.conftest import as_user
from tests.test_05_07_curriculum import SPEC
from tests.test_08_09_generation import no_network, setup  # noqa: F401  (fixture)

API = "/api/v1"


def _handout(c, course_id):
    from tests.pdfs import make_pdf
    page = f"{SPEC['code']} {SPEC['title']}\nCourse outcomes\nCO1 Explain joins (L2)\nPO1 Engineering knowledge\nPrerequisite: Database basics"
    r = c.post(f"{API}/courses/{course_id}/sources", data={"kind": "handout", "rights": "owned"},
               files={"file": ("handout.pdf", make_pdf([page]), "application/pdf")})
    assert r.status_code == 201 and r.json()["status"] == "extracted", r.json()


def test_sample_reading_proposes_and_admin_applies(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    c, course, vid, _ = setup(db)
    _handout(c, course["id"])
    got = c.get(f"{API}/versions/{vid}/ai-read").json()
    assert got["proposal"] is None and got["estimate"]["pages"] == 1 and got["estimate"]["cost_paise"] == "0"
    assert as_user("fac@a.example.org").post(f"{API}/versions/{vid}/ai-read").status_code == 403
    edges_before = db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.type == "requires")).all()
    prop = c.post(f"{API}/versions/{vid}/ai-read").json()
    assert prop["provider"] == "fixture" and prop["topics"] and prop["prerequisite_courses"] and prop["applied"] == []
    assert len(db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.type == "requires")).all()) == len(edges_before)  # nothing changed yet

    done = c.post(f"{API}/versions/{vid}/ai-read/apply", json={"parts": ["topics", "prerequisites", "prerequisite_courses"]}).json()
    assert done["topics"] == len(prop["topics"]) and done["prerequisite_courses"] == 2
    found = db.scalars(select(KnowledgeNode).where(KnowledgeNode.kind == "foundation", KnowledgeNode.external_id.like("PC-%"))).all()
    assert {n.parent_external_id for n in found} == {"PC-SAMPLE-FOUNDATIONS"} and all(n.attrs["btl"] == 2 for n in found)
    new = db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.source_id.like("PC-%"), KnowledgeEdge.type == "requires")).all()
    assert new and all(e.status == "proposed" for e in new)  # staff approve links on the Prerequisites step
    again = c.post(f"{API}/versions/{vid}/ai-read/apply", json={"parts": ["prerequisite_courses"]}).json()
    assert again["prerequisite_courses"] == 0  # applying twice adds nothing
    assert c.post(f"{API}/versions/{vid}/ai-read/apply", json={"parts": ["everything"]}).status_code == 422


def test_live_reading_is_metered_and_never_makes_official_facts(db, monkeypatch):
    c, course, vid, t = setup(db)
    _handout(c, course["id"])
    assert c.post(f"{API}/versions/{vid}/ai-read").json()["error"]["code"] == "ai_unavailable"  # AI off
    c.put(f"{API}/admin/ai", json={"gemini_key": "k-test", "gemini_model": "gemini-test"})
    assert c.post(f"{API}/admin/ai/estimate", json={"template": "write", "calls": 2}).json()["note"].startswith("AI is off")
    r = c.post(f"{API}/admin/ai/price", json={"input_rupees_per_million": "25", "output_rupees_per_million": "200", "source": "test price"})
    assert r.status_code == 201
    db.add(Budget(tenant_id=t.id, scope="global", cap_paise=10_000_000))
    db.commit()
    assert c.put(f"{API}/admin/ai", json={"mode": "live"}).json()["mode"] == "live"
    est = c.post(f"{API}/admin/ai/estimate", json={"template": "write", "calls": 2}).json()
    assert Decimal(est["cost_paise"]) == Decimal("6000") * Decimal("0.0025") + Decimal("16000") * Decimal("0.02")  # ₹25 / ₹200 per million
    seen = {}

    def fake(key, model, system, user, max_output):
        seen["user"] = user
        return json.dumps({
            "outcomes": [{"code": "CO1", "text": "Explain joins", "btl": 2, "citations": []}],
            "programme_outcomes": [{"kind": "PO", "code": "PO1", "text": "Engineering knowledge", "citations": []}],
            "co_po": [{"co": "CO1", "po": "PO1", "strength": 3, "citations": []}, {"co": "CO1", "po": "PO9", "strength": 2, "citations": []}],
            "topics": [{"id": "W3.1", "name": "x", "module": None, "co": "CO1", "btl": 2, "citations": []},
                       {"id": None, "name": "Outer joins", "module": "1", "co": "CO1", "btl": 3, "citations": []}],
            "prerequisites": [{"before": "W3.1", "after": "Outer joins", "reason": "r", "citations": []},
                              {"before": "Outer joins", "after": "W3.1", "reason": "cycle", "citations": []}],
            "prerequisite_courses": [{"name": "Database basics", "code": "DB100", "concepts": ["Tables", "Keys"],
                                      "needed_by": ["W3.1"], "reason": "named in the syllabus", "citations": []}],
            "gaps": []}), {"input": 4000, "cached": 0, "output": 2000}, "resp-intake"
    monkeypatch.setattr(gateway, "_gemini", fake)
    prop = c.post(f"{API}/versions/{vid}/ai-read").json()
    assert "Database basics" in seen["user"] and "<document" in seen["user"]  # the handout text went in as quoted evidence
    assert Decimal(prop["cost_paise"]) == Decimal(4000) * Decimal("0.0025") + Decimal(2000) * Decimal("0.02")
    done = c.post(f"{API}/versions/{vid}/ai-read/apply", json={"parts": ["outcomes", "topics", "prerequisites", "prerequisite_courses"]}).json()
    assert done["prerequisites"] == 1  # the cycle was refused
    po = db.scalar(select(Outcome).where(Outcome.kind == "PO", Outcome.code == "PO1"))
    assert po.official is False and po.source.startswith("AI reading")
    links = db.scalars(select(OutcomeLink)).all()
    assert [(x.co_code, x.po_code, x.approved) for x in links] == [("CO1", "PO1", False)]  # unknown PO9 dropped
    assert db.scalar(select(KnowledgeNode).where(KnowledgeNode.name == "Outer joins")).attrs["btl"] == 3
    assert db.scalar(select(KnowledgeNode).where(KnowledgeNode.external_id == "PC-DB100.2")).name == "Keys"
    spend = c.get(f"{API}/courses/{course['id']}/ai-spend").json()
    assert spend["calls"] == 1 and spend["by"][0]["template"] == "intake" and Decimal(spend["total_paise"]) == Decimal(prop["cost_paise"])
    assert db.scalar(select(ModelUsage.purpose)) == "intake:read"


def test_build_with_prerequisites_mindmap_and_level(db, monkeypatch, no_network):  # noqa: F811
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    c, _, vid, t = setup(db)
    target = "W7.2"
    db.add(KnowledgeEdge(tenant_id=t.id, version_id=vid, source_id="W3.1", target_id=target, type="requires", status="approved"))
    db.commit()
    body = {"version_id": vid, "node_ids": [target], "formats": ["lesson", "slides", "mindmap"], "prerequisites": True}
    est = c.post(f"{API}/builds/estimate", json=body).json()
    assert est["added_prerequisites"] and est["nodes"] == 1 + len(est["added_prerequisites"]) and est["cost_paise"] == "0"
    b = c.post(f"{API}/builds", json=body).json()
    assert b["options"]["node_ids"][-1] == target and set(est["added_prerequisites"]) <= set(b["options"]["node_ids"])
    mm = db.scalar(select(Asset).where(Asset.key == f"mindmap:{target}:standard:en"))
    assert mm.kind == "mindmap" and len(mm.content["branches"]) == 4 and mm.depends_on == [f"lesson:{target}:standard:en"]
    for pre in est["added_prerequisites"]:
        assert db.scalar(select(Asset).where(Asset.key == f"lesson:{pre}:standard:en")) is not None
    sys, user = gateway.build_prompt("write", {"target_btl": "L3 Apply"}, [])
    assert "TARGET_BTL" in user and "L3 Apply" in user

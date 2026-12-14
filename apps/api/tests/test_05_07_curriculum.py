import json
from pathlib import Path

from app import graph
from app.outcomes import distinct_evidence
from tests import factory as f
from tests.conftest import as_user
from tests.pdfs import make_pdf

SPEC = json.loads((Path(__file__).resolve().parents[3] / "tutor-spec" / "course.json").read_text())


def setup(db):
    t = f.tenant(db)
    f.user(db, t, "admin@a.example.org", "admin")
    f.user(db, t, "coord@a.example.org", "coordinator")
    f.user(db, t, "fac@a.example.org", "faculty")
    f.user(db, t, "s@a.example.org", "learner")
    db.commit()
    c = as_user("admin@a.example.org")
    course = c.post("/api/v1/courses", json={"code": SPEC["code"], "title": SPEC["title"], "weeks": 12}).json()
    vid = course["versions"][0]["id"]
    assert c.post(f"/api/v1/versions/{vid}/outline/import", json=SPEC).status_code == 200
    return c, course, vid


# ---------------------------------------------------------------- 05
def test_seed_course_json_structure(db):
    c, _, vid = setup(db)
    o = c.get(f"/api/v1/versions/{vid}/outline").json()
    assert o["counts"]["module"] == 6
    assert o["counts"]["week"] == 12
    assert o["counts"]["concept"] == 39
    assert o["counts"]["foundation"] == 9 and o["counts"]["cluster"] == 3
    w31 = next(n for n in o["nodes"] if n["id"] == "W3.1")
    assert "po_mapping" in w31["attrs"]["pending"] and w31["attrs"]["co"] == "CO2"
    m = c.get(f"/api/v1/versions/{vid}/mappings").json()
    assert {x["code"] for x in m["cos"]} == {f"CO{i}" for i in range(1, 7)}
    assert m["pos"] == []  # never fabricated
    assert any(b["code"] == "po_unconfirmed" for b in m["blockers"])


def test_parser_from_handout_with_page_refs(db):
    c, course, _ = setup(db)
    text = ("Module 1: Business questions\nWeek 1: CEO decisions; Issue trees\n- Testable hypotheses\n"
            "CO1: Frame business questions\nModule 2: SQL and Python\nWeek 3: SQL joins\n"
            "This paragraph describes something long enough to be ambiguous for the parser.")
    c.post(f"/api/v1/courses/{course['id']}/sources", data={"kind": "handout", "rights": "owned"},
           files={"file": ("h.pdf", make_pdf([text]), "application/pdf")})
    nv = c.post(f"/api/v1/courses/{course['id']}/versions")
    assert nv.status_code == 409  # draft already exists
    vid = course["versions"][0]["id"]
    r = c.post(f"/api/v1/versions/{vid}/outline/parse", json={}).json()
    assert r["concepts"] == 4 and r["ai_used"] is False and len(r["ambiguous_blocks"]) == 1
    nodes = c.get(f"/api/v1/versions/{vid}/outline").json()["nodes"]
    w = next(n for n in nodes if n["name"] == "Issue trees")
    assert w["attrs"]["sources"][0]["page"] == 1 and "co" in w["attrs"]["pending"]


def test_edit_merge_split_reorder_and_frozen_release(db):
    c, course, vid = setup(db)
    nodes = c.get(f"/api/v1/versions/{vid}/outline").json()["nodes"]
    # reorder + rename via PUT
    for n in nodes:
        if n["id"] == "W1.1":
            n["name"], n["position"] = "CEO decision framing", 99
    assert c.put(f"/api/v1/versions/{vid}/outline", json={"nodes": nodes}).json()["change"]["changed"] == ["W1.1"]
    # removing a node with dependency links is refused unless explicit
    without = [n for n in nodes if n["id"] != "F4"]
    r = c.put(f"/api/v1/versions/{vid}/outline", json={"nodes": without})
    assert r.status_code == 409 and r.json()["error"]["code"] == "dangling_edges"
    assert c.post(f"/api/v1/versions/{vid}/outline/merge", json={"keep": "W2.1", "remove": "W2.2"}).status_code == 200
    g = c.get(f"/api/v1/versions/{vid}/graph").json()
    assert not any("W2.2" in (e["source_id"], e["target_id"]) for e in g["edges"])
    assert c.post(f"/api/v1/versions/{vid}/outline/split",
                  json={"node": "W5.4", "parts": [{"id": "W5.4", "name": "Layout grid"}, {"id": "W5.5", "name": "Layout flow"}]}
                  ).status_code == 200
    g = c.get(f"/api/v1/versions/{vid}/graph").json()
    assert {"source_id": "F6", "target_id": "W5.5"}.items() <= next(
        e for e in g["edges"] if e["target_id"] == "W5.5" and e["type"] == "requires").items()
    bad = c.put(f"/api/v1/versions/{vid}/outline", json={"nodes": [{"id": "X", "kind": "module", "name": "x"}]})
    assert bad.json()["error"]["code"] == "invalid_outline"


def test_version_diff_and_staff_roles(db):
    c, course, vid = setup(db)
    fac, s = as_user("fac@a.example.org"), as_user("s@a.example.org")
    assert fac.get(f"/api/v1/versions/{vid}/outline").status_code == 200
    assert fac.post(f"/api/v1/versions/{vid}/outline/import", json=SPEC).status_code == 403
    assert s.get(f"/api/v1/versions/{vid}/outline").status_code == 403


# ---------------------------------------------------------------- 06
def test_cycle_rules_pure():
    assert graph.find_cycle([("A", "B"), ("B", "A")]) in (["A", "B", "A"], ["B", "A", "B"])
    probs = graph.validate_edges({"A", "B"}, [{"source_id": "A", "target_id": "B", "type": "requires"},
                                              {"source_id": "B", "target_id": "A", "type": "requires"}])
    assert probs[0]["code"] == "hard_cycle" and probs[0]["path"][0] == probs[0]["path"][-1]
    assert graph.validate_edges({"A", "B"}, [{"source_id": "A", "target_id": "B", "type": "related"},
                                             {"source_id": "B", "target_id": "A", "type": "related"}]) == []
    codes = {p["code"] for p in graph.validate_edges({"A"}, [{"source_id": "A", "target_id": "A", "type": "requires"},
                                                             {"source_id": "A", "target_id": "Z", "type": "requires"}])}
    assert {"self_link", "dangling"} <= codes


def test_graph_api_rejects_hard_cycle_allows_related(db):
    c, _, vid = setup(db)
    edges = [e for e in c.get(f"/api/v1/versions/{vid}/graph").json()["edges"] if e["type"] != "contains"]
    bad = [*edges, {"source_id": "W3.1", "target_id": "F4", "type": "requires"}]
    r = c.put(f"/api/v1/versions/{vid}/graph", json={"edges": bad})
    assert r.status_code == 422
    cyc = next(p for p in r.json()["error"]["details"]["problems"] if p["code"] == "hard_cycle")
    assert "F4" in cyc["path"] and "W3.1" in cyc["path"]
    ok = [*edges, {"source_id": "W3.1", "target_id": "W6.2", "type": "related"},
          {"source_id": "W6.2", "target_id": "W3.1", "type": "related"}]
    assert c.put(f"/api/v1/versions/{vid}/graph", json={"edges": ok}).status_code == 200
    dangling = [*edges, {"source_id": "NOPE", "target_id": "W3.1", "type": "requires"}]
    assert c.put(f"/api/v1/versions/{vid}/graph", json={"edges": dangling}).status_code == 422


def test_foreign_key_gap_blocks_joins_not_charts(db):
    c, _, vid = setup(db)
    edges = c.get(f"/api/v1/versions/{vid}/graph").json()["edges"]
    status = {"F4": "support", "F3": "verified", "F6": "verified"}
    joins = graph.readiness(edges, status, "W3.1")
    charts = graph.readiness(edges, status, "W5.1")
    assert joins["unmet"] == ["F4"] and not joins["ready"] and joins["reading_open"]
    assert charts["ready"] and charts["unmet"] == []
    assert graph.readiness(edges, {}, "W3.1")["unassessed"] == ["F4"]  # missing data is not failure


# ---------------------------------------------------------------- 07
def test_mappings_matrix_official_po_rules(db):
    c, _, vid = setup(db)
    coord = as_user("coord@a.example.org")
    r = coord.put(f"/api/v1/versions/{vid}/mappings", json={"outcomes": [
        {"kind": "PO", "code": "PO1", "text": "x", "official": True, "source": "Handout p2"}]})
    assert r.status_code == 403  # only admin confirms official codes
    r = c.put(f"/api/v1/versions/{vid}/mappings", json={"outcomes": [{"kind": "PO", "code": "PO1", "official": True}]})
    assert r.json()["error"]["code"] == "official_requires_source"
    r = c.put(f"/api/v1/versions/{vid}/mappings", json={
        "outcomes": [{"kind": "PO", "code": "PO1", "text": "Apply analytics", "official": True, "source": "Programme handbook p4"}],
        "links": [{"co": "CO2", "po": "PO1", "strength": 3, "approved": True}],
        "mappings": [{"target_type": "question", "target_ref": "Q-W3.1-1", "knowledge_id": "W3.1", "co_code": "CO2", "btl": 3}]})
    assert r.status_code == 200, r.text
    m = r.json()
    row = next(x for x in m["rows"] if x["knowledge_id"] == "W3.1")
    assert row["items"]["question"] == 1
    assert "W3.2" in m["unassessed_concepts"]
    assert c.put(f"/api/v1/versions/{vid}/mappings", json={"links": [{"co": "CO9", "po": "PO1", "strength": 1}]}
                 ).status_code == 422
    chk = c.get(f"/api/v1/versions/{vid}/publication-check").json()
    assert not chk["official_ready"] and any(b["code"] == "co_statement_missing" for b in chk["blockers"])


def test_shared_question_counted_once():
    rows = [{"learner": "a", "item": "Q1", "at": 1, "ok": False}, {"learner": "a", "item": "Q1", "at": 2, "ok": True},
            {"learner": "a", "item": "Q2", "at": 3, "ok": True}, {"learner": "b", "item": "Q1", "at": 1, "ok": True}]
    d = distinct_evidence(rows)
    assert len(d) == 3 and next(r for r in d if r["learner"] == "a" and r["item"] == "Q1")["ok"] is True

"""Course intake from real-world documents: a unit/session handout PDF and an SLM course page (HTML) parse into
modules, weeks or units, topics and course outcomes; builds use the right teaching pages; drafts and empty templates
land in the shape learners see; nothing empty can be released; and the parsed course reaches a learner."""
import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.extraction import extract, layout_tables, sniff
from app.models import Asset, Item
from tests import factory as f
from tests.conftest import as_user
from tests.pdfs import columns_pdf, make_pdf

API = "/api/v1"
CODE = "26RA2001"
HANDOUT = [
    f"COURSE HANDOUT {CODE} Retail Analytics", "Course Outcomes",
    [(40, "CO"), (90, "Statement"), (460, "BTL")],
    [(40, "CO1"), (90, "Explain how retail KPIs support pricing and stocking decisions"), (460, "2")],
    [(40, "CO2"), (90, "Apply SQL joins to sales data without double counting"), (460, "3")],
    "UNIT - I : FOUNDATIONS OF RETAIL ANALYTICS", "Retail KPIs, basket size, conversion rate.",
    "UNIT - II : SQL FOR SALES DATA", "Left join, fan-out and double counting.",
    "Session Plan",
    [(40, "S.No"), (80, "Unit"), (120, "Topic"), (360, "CO"), (400, "BTL"), (440, "Hours")],
    [(40, "1"), (80, "I"), (120, "Retail KPIs"), (360, "CO1"), (400, "2"), (440, "2")],
    [(40, "2"), (80, "I"), (120, "Basket size and conversion"), (360, "CO1"), (400, "2"), (440, "1")],
    [(40, "3"), (80, "II"), (120, "Left join"), (360, "CO2"), (400, "3"), (440, "2")],
    [(40, "4"), (80, "II"), (120, "Fan-out and double counting"), (360, "CO2"), (400, "3"), (440, "1")],
    "Text Books", "1. A. Author, Retail Analytics, 2020",
]
NOTES = ("Unit II notes. Left join keeps every customer even when there are no orders; the order columns are NULL. "
         "Use a left join to find customers who never ordered.")
SLM = f"""<!doctype html><html><head><title>{CODE}</title><style>.x{{}}</style><script>alert(1)</script></head><body>
<nav><a>Module 1 · Business Question Decomposition</a><a>W1</a><a>Module 2 · SQL + Python Data Extraction</a></nav>
<h2>Course outcomes (COs)</h2>
<table><tr><th>CO</th><th>Statement</th><th>Bloom's level</th><th>Module · Weeks</th></tr>
<tr><td>CO1</td><td>Translate a CEO-level question into an analysis plan.</td><td>L3 Apply</td><td>M1 · W1–W2</td></tr>
<tr><td>CO2</td><td>Use SQL and Python to extract and analyse data.</td><td>L4 Analyse</td><td>M2 · W3</td></tr></table>
<h2>Syllabus → week map</h2>
<table><tr><th>Week</th><th>Syllabus topics</th><th>Weekly practical</th></tr>
<tr><td>W1</td><td>M1: CEO question → analytics deliverable · hypothesis → analysis plan</td><td>Decomposition workshop</td></tr>
<tr><td>W2</td><td>M1: data-requirement specification (tables, joins, time windows) · stakeholder interviews</td><td>Interview</td></tr>
<tr><td>W3</td><td>M2: production SQL (complex joins, window functions, CTEs) · performance tuning</td><td>SQL workshop</td></tr></table>
<table><tr><th>Week</th><th>Expected outcome</th></tr><tr><td>W1</td><td>Decision template for a team project</td></tr>
<tr><td>W2</td><td>Data spec</td></tr></table></body></html>"""


def world(db):
    t = f.tenant(db)
    for email, role in (("adm@r.example.org", "admin"), ("co@r.example.org", "coordinator"), ("fac@r.example.org", "faculty")):
        f.user(db, t, email, role)
    stu = f.user(db, t, "s@r.example.org")
    db.commit()
    return t, stu, *(as_user(e) for e in ("adm@r.example.org", "co@r.example.org", "fac@r.example.org", "s@r.example.org"))


def upload(c, cid, name, data, kind, mime="application/pdf"):
    r = c.post(f"{API}/courses/{cid}/sources", data={"kind": kind, "rights": "owned"}, files={"file": (name, data, mime)})
    assert r.status_code == 201, r.text
    doc = c.get(f"{API}/sources/{r.json()['id']}").json()
    assert doc["status"] == "extracted", doc
    return doc


def test_layout_tables_keep_columns_and_wrapped_cells():
    lines = [(1, " Week   Syllabus topics                  Practical"), (1, " W1     M1: CEO question · issue        Workshop one"),
             (1, "        trees and plans                  (three cases)"), (1, " W2     M1: data-                        Interviews"),
             (1, "        quality checks · stakeholders"), (1, "This prose line runs across the whole page and therefore ends the table here.")]
    [(page, rows)] = layout_tables(lines)
    assert page == 1 and rows[1] == ["W1", "M1: CEO question · issue trees and plans", "Workshop one (three cases)"]
    assert rows[2][1] == "M1: data-quality checks · stakeholders"  # a hyphen at a line end is kept (compound words)


def test_html_course_page_is_read_as_text_and_tables_without_scripts():
    data = SLM.encode()
    assert sniff(data, "page.html") == "html"
    pages, flags = extract(data, "html")
    text = "\n".join(p["text"] for p in pages)
    assert not flags and "alert(" not in text and ".x{" not in text
    assert any(t[0][:2] == ["Week", "Syllabus topics"] for p in pages for t in p["tables"])


def test_handout_with_units_session_table_and_co_table(db):
    _, _, adm, *_ = world(db)
    c = adm.post(f"{API}/courses", json={"code": CODE, "title": "Retail Analytics", "discipline": "management"}).json()
    upload(adm, c["id"], "handout.pdf", columns_pdf(HANDOUT), "handout")
    vid = c["versions"][0]["id"]
    r = adm.post(f"{API}/versions/{vid}/outline/parse", json={}).json()
    assert (r["modules"], r["concepts"], r["outcomes"]) == (2, 4, 2), r
    nodes = {n["id"]: n for n in adm.get(f"{API}/versions/{vid}/outline").json()["nodes"]}
    assert nodes["M1"]["name"] == "Foundations of Retail Analytics" and nodes["M2"]["name"] == "SQL for Sales Data"
    lj = nodes["U2.1"]
    assert lj["name"] == "Left join" and lj["parent"] == "M2"
    assert (lj["attrs"]["co"], lj["attrs"]["btl"], lj["attrs"]["hours"]) == ("CO2", 3, 2.0)
    assert "co" not in lj["attrs"]["pending"] and "competency" in lj["attrs"]["pending"]
    cos = {o["code"]: o for o in adm.get(f"{API}/versions/{vid}/mappings").json()["cos"]}
    assert cos["CO2"]["target_btl"] == 3 and cos["CO2"]["text"].startswith("Apply SQL joins")
    assert "Text Books" not in str(nodes) and "Author" not in str(nodes)  # reading lists are not topics


def test_slm_course_page_html_gives_weeks_module_titles_and_co_mapping(db):
    _, _, adm, *_ = world(db)
    c = adm.post(f"{API}/courses", json={"code": CODE, "title": "Analytics", "discipline": "management"}).json()
    upload(adm, c["id"], "slm.html", SLM.encode(), "slm", "text/html")
    vid = c["versions"][0]["id"]
    r = adm.post(f"{API}/versions/{vid}/outline/parse", json={}).json()
    assert (r["modules"], r["weeks"], r["concepts"], r["outcomes"]) == (2, 3, 6, 2), r
    nodes = {n["id"]: n for n in adm.get(f"{API}/versions/{vid}/outline").json()["nodes"]}
    assert nodes["M1"]["name"] == "Business Question Decomposition"
    assert nodes["W2.1"]["name"] == "Data-requirement specification (tables, joins, time windows)"  # commas in brackets kept
    assert (nodes["W3.1"]["attrs"]["co"], nodes["W3.1"]["attrs"]["btl"], nodes["W3.1"]["parent"]) == ("CO2", 4, "WK3")
    assert nodes["WK3"]["parent"] == "M2"
    assert not any("Decision template" in n["name"] for n in nodes.values())  # project tables are not the syllabus


@pytest.mark.parametrize("mode", ["off", "fixture"])
def test_pdf_to_learner_with_grounded_drafts(db, monkeypatch, mode):
    monkeypatch.setattr(settings, "ai_mode", mode)
    t, stu, adm, co, fac, cl = world(db)
    c = adm.post(f"{API}/courses", json={"code": CODE, "title": "Retail Analytics", "discipline": "management"}).json()
    vid = c["versions"][0]["id"]
    upload(adm, c["id"], "handout.pdf", columns_pdf(HANDOUT), "handout")
    notes = upload(adm, c["id"], "unit2-notes.pdf", make_pdf([NOTES]), "notes")
    assert adm.post(f"{API}/versions/{vid}/outline/parse", json={}).json()["concepts"] == 4
    assert adm.post(f"{API}/versions/{vid}/approve-structure").status_code == 200

    b = adm.post(f"{API}/builds", json={"version_id": vid, "node_ids": ["U2.1"], "formats": ["lesson", "slides"]}).json()
    assert b["status"] == "done", b
    db.expire_all()
    lesson = db.scalar(select(Asset).where(Asset.key == "lesson:U2.1:standard:en"))
    assert lesson.source_refs and all(ref.startswith(f"P{notes['id'].replace('-', '')[:8]}") for ref in lesson.source_refs)  # notes, not the handout
    slides = list(db.scalars(select(Asset).where(Asset.kind == "slide", Asset.node_id == "U2.1")))
    if mode == "off":
        assert lesson.content["skeleton"] and lesson.origin == "template" and not slides
        assert "Left join keeps every customer" in lesson.content["source_excerpts"][0]["text"]
        assert co.post(f"{API}/versions/{vid}/items/generate", json={"knowledge_id": "U2.1"}).status_code == 503
    else:
        assert lesson.origin == "fixture" and "Left join keeps every customer" in lesson.content["what"]
        assert lesson.content["source_refs"][0]["source"] == "unit2-notes.pdf"
        assert [s.key for s in slides] == ["slide:U2.1:en:01"] and slides[0].content["deck"] == "U2.1:en"
        g = co.post(f"{API}/versions/{vid}/items/generate", json={"knowledge_id": "U2.1"})
        assert g.status_code == 201, g.text
        item = db.scalar(select(Item).where(Item.external_id == g.json()["created"][0]["external_id"]))
        assert "unit2-notes.pdf p1" in item.source

    # an empty or unchanged template can never reach learners
    fac.post(f"{API}/review/asset/{lesson.id}", json={"decision": "accept"})
    rc = co.get(f"{API}/versions/{vid}/release-check").json()
    if mode == "off":
        assert any(x["code"] == "lesson_incomplete" and x["ref"] == lesson.key for x in rc["blockers"])
    written = {**lesson.content, "what": "A left join keeps every row of the left table.", "target": "Choose a left join to keep unmatched rows.",
               "recap": ["Left keeps every left row"]}
    written.pop("skeleton", None)
    assert fac.put(f"{API}/assets/{lesson.id}", json={"content": written, "note": "written from the unit notes"}).status_code == 200
    assert fac.post(f"{API}/review/asset/{lesson.id}", json={"decision": "accept"}).status_code == 200
    for s in slides:
        assert fac.post(f"{API}/review/asset/{s.id}", json={"decision": "accept"}).status_code == 200

    outcomes = [{"kind": "CO", "code": f"CO{i}", "text": f"Outcome {i} (test)", "target_btl": 3} for i in (1, 2)]
    r = adm.put(f"{API}/versions/{vid}/mappings", json={
        "outcomes": [*outcomes, {"kind": "PO", "code": "PO1", "text": "Use data in decisions", "official": True, "source": "Test handbook p2"}],
        "links": [{"co": f"CO{i}", "po": "PO1", "strength": 2, "approved": True} for i in (1, 2)]})
    assert r.status_code == 200, r.text
    rc = co.get(f"{API}/versions/{vid}/release-check").json()
    assert rc["ready"], rc["blockers"]
    o = f.offering(db, t, code="RA", version=False)
    o.course_id = uuid.UUID(c["id"])
    db.commit()
    assert co.post(f"{API}/versions/{vid}/publish", json={"offering_ids": [str(o.id)], "label": "Pilot"}).status_code == 200
    assert co.post(f"{API}/admin/enrollments", json={"user_id": str(stu.id), "offering_id": str(o.id)}).status_code == 201

    m = {n["id"]: n for n in cl.get(f"{API}/offerings/{o.id}/my-map").json()["nodes"]}
    assert m["U2.1"]["material"] == "partial" and m["U1.1"]["material"] == "in_preparation"
    mat = cl.get(f"{API}/nodes/U2.1/assets", params={"offering_id": str(o.id)}).json()
    lc = mat["lessons"][0]["content"]
    assert lc["what"].startswith("A left join") and "source_excerpts" not in lc and "skeleton" not in lc
    assert len(mat["slides"]["items"]) == (1 if mode == "fixture" else 0)

"""Topic material from the course page itself: sections parsed in order, notes/slides/questions saved with no model, LaTeX kept for the browser to typeset."""
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app import coursepage
from app.models import Asset, Item, KnowledgeNode, Rubric
from tests.test_15_map import world

PAGE = """<html><body>
<table class="lo"><tr><th>By the end of Week 1 you can…</th><th>CO</th><th>Bloom's level</th></tr>
<tr><td>Decompose revenue growth into drivers with logarithms</td><td>CO1</td><td>L3 Apply</td></tr></table>
<div class="concept" data-cid="w1-c1"><h2 data-s="1.1 Driver decomposition">1.1 Driver decomposition</h2><div class="lpath"></div>
<div class="keyidea"><div class="kh"><span class="kic">★</span>Big idea</div><p>Growth rates do not add but their logarithms do.</p>
<div class="analogy"><span class="ah">Think of it like this</span> Compound interest: 10% then 10% is 21%.</div></div>
<div class="bizcase"><div class="kh"><span class="kic">₹</span>In the business · Retail<span class="bill">illustrative scenario</span></div>
<p class="bwho">Category manager</p><div class="bgrid"><div><b>The situation</b><p>Revenue grew 18%.</p></div>
<div><b>How this concept helps</b><p>It splits growth exactly.</p></div><div><b>Decision and value</b><p>Fix traffic first.</p></div></div>
<div class="bask"><b>Questions a manager should ask</b><ul><li>Which driver moved?</li></ul></div></div>
<p>For revenue \\(R = C \\times A\\) the logs add:</p> $$ \\ln\\frac{R_1}{R_0} = \\ln\\frac{C_1}{C_0} + \\ln\\frac{A_1}{A_0} $$
<div class="pyc" data-lang="py"><textarea class="pyc-ed">print(1 &lt; 2)</textarea><div class="pyc-flow" data-flow='["Compare", "Print"]'></div>
<pre class="pyc-exp">True</pre></div>
<div class="worked"><div class="kh">Worked example</div><p>Customers 4.0 to 5.2 lakh: 26.2 log points.</p></div>
<div class="pitfalls"><div class="kh">Common mistakes</div><ul><li>Adding percentage growth rates.</li></ul></div>
<div class="qcheck"><div class="qq" data-a="1"><p class="qs"><b>Q1.</b> Customers +20%, AOV +10%. Revenue growth?</p><div class="qopts">
<button class="qo"><span class="ql">A</span><span>30%</span></button>
<button class="qo"><span class="ql">B</span><span>32%</span></button></div>
<div class="qwhy"><span class="qv"></span> 1.2 × 1.1 = 1.32.</div></div></div></div>
<div class="q" id="cc1-q1"><div class="qh"><span class="chip co">CO1</span><span class="chip bl">L4 Analyse</span>
<span>Q1 · Rebuild the tree</span></div>
<p>Profit fell 20% with flat volume. Critique the tree Revenue, Costs, Competition and rebuild it.</p>
<div class="sol"><div class="hint"><b>Hint 1.</b> Which branches are identity terms?</div>
<div class="full-sol"><p>Competition acts through revenue, so it overlaps.</p>
<div class="tw"><table class="rub"><tr><th colspan="5">Q1 rubric · 10 marks</th></tr>
<tr><th>Criterion</th><th>Weight</th><th>Excellent</th><th>Good</th><th>Needs work</th></tr>
<tr><td><b>Critique</b></td><td>40%</td><td>Explains the overlap</td><td>Says not MECE</td><td>None</td></tr>
<tr><td><b>Rebuilt tree</b></td><td>60%</td><td>Identity based</td><td>Partly</td><td>Topic list</td></tr></table></div></div></div></div>
</body></html>"""


def test_parse_keeps_blocks_in_order_and_keeps_latex_for_typesetting():
    page = coursepage.parse(PAGE)
    s = page["sections"]["1.1 Driver decomposition"]
    assert s["big_idea"].startswith("Growth rates") and s["analogy"].startswith("Compound interest")
    assert s["case"]["industry"] == "Retail" and s["case"]["illustrative"] and s["case"]["decision"] == "Fix traffic first."
    assert s["ask"] == ["Which driver moved?"]
    kinds = [b["kind"] for b in s["blocks"]]
    assert kinds == ["p", "formula", "code", "worked"]
    assert s["blocks"][0]["text"] == "For revenue \\(R = C \\times A\\) the logs add:"
    assert s["blocks"][1]["text"] == "\\[\\ln\\frac{R_1}{R_0} = \\ln\\frac{C_1}{C_0} + \\ln\\frac{A_1}{A_0}\\]"
    assert s["blocks"][2]["code"] == "print(1 < 2)" and s["blocks"][2]["flow"] == ["Compare", "Print"] and s["blocks"][2]["output"] == "True"
    quick = {"stem": "Customers +20%, AOV +10%. Revenue growth?", "options": ["30%", "32%"], "answer": 1, "media": [], "why": "1.2 × 1.1 = 1.32."}
    assert s["checks"] == [quick]
    assert page["outcomes"][1][0] == {"text": "Decompose revenue growth into drivers with logarithms", "co": "CO1", "btl": 3}
    cc = page["checks"][0]
    assert cc["btl"] == 4 and cc["hints"] == ["Which branches are identity terms?"] and [r[0] for r in cc["rubric"]["rows"]] == ["Critique", "Rebuilt tree"]


def test_load_saves_notes_slides_and_questions_without_a_model(db):
    _, v, _ = world(db)
    nodes = [n for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept"))]
    a, b = nodes[0], nodes[1]
    for n in (a, b):  # two topics taught by the same section share its quick check
        n.attrs = {**(n.attrs or {}), "sections": ["1.1 Driver decomposition"], "co": "CO1"}
        flag_modified(n, "attrs")
    db.flush()
    out = coursepage.load(db, v, PAGE, "course page.html")
    db.commit()
    assert out["problems"] == [] and out["sections"] == 1 and out["concept_checks"] == 1
    lesson = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == f"lesson:{a.external_id}:standard:en"))
    assert lesson.origin == "course_page" and lesson.content["sections"][0]["ref"] == "1.1 Driver decomposition"
    assert lesson.content["what"] and lesson.content["target"] == "Decompose revenue growth into drivers with logarithms"
    quick = db.scalar(select(Item).where(Item.version_id == v.id, Item.external_id == "CP-w1-c1-1"))
    assert sorted(quick.knowledge_ids) == sorted([a.external_id, b.external_id]) and quick.scoring["key"] == [1] and quick.btl == 3
    case = db.scalar(select(Item).where(Item.version_id == v.id, Item.external_id == "CP-cc1-q1"))
    assert case.type == "case" and case.btl == 4 and case.difficulty == 4 and case.marks == 10
    rub = db.scalar(select(Rubric).where(Rubric.version_id == v.id, Rubric.external_id == case.rubric_id))
    assert [c["max"] for c in rub.criteria] == [4.0, 6.0]
    deck = list(db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.kind == "slide", Asset.node_id == a.external_id)))
    assert len(deck) >= 4 and all(x.origin == "course_page" for x in deck)
    mm = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == f"mindmap:{a.external_id}:standard:en"))
    assert mm.content["branches"][0]["label"] == "What it is"


def test_reviewer_accepts_course_page_drafts_together_but_not_ai_drafts(db):
    from app.models import ReviewComment, Tenant
    from tests import factory as f
    from tests.conftest import as_user

    o, v, stu = world(db)
    a = next(iter(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept"))))
    a.attrs = {**(a.attrs or {}), "sections": ["1.1 Driver decomposition"], "co": "CO1"}
    flag_modified(a, "attrs")
    v.status = "draft"
    coursepage.load(db, v, PAGE, "course page.html")
    ai = Asset(tenant_id=v.tenant_id, version_id=v.id, key="lesson:AIX:standard:en", kind="lesson", node_id=a.external_id, language="en",
               level="standard", status="draft", origin="ai", content={"what": "x", "target": "y"})
    db.add(ai)
    f.user(db, db.get(Tenant, v.tenant_id), "rev@a.example.org", "faculty")
    db.commit()
    url = f"/api/v1/versions/{v.id}/review/accept-course-page"
    assert as_user("stu@a.example.org").post(url, json={"what": "material"}).status_code in (403, 404)
    rev = as_user("rev@a.example.org")
    r = rev.post(url, json={"what": "material"})
    assert r.status_code == 200, r.text
    mat = list(db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.origin == "course_page", Asset.kind.in_(("lesson", "slide", "mindmap")))))
    db.expire_all()
    assert r.json()["accepted"] >= 6 and all(db.get(Asset, x.id).status == "approved" for x in mat)
    assert db.get(Asset, ai.id).status == "draft"  # AI drafts are never accepted in bulk
    q = rev.post(url, json={"what": "questions"}).json()
    cp = db.scalars(select(Item).where(Item.external_id.startswith("CP-"), Item.version_id == v.id))
    assert q["accepted"] == 2 and all(i.status == "approved" for i in cp)
    assert db.scalar(select(ReviewComment).where(ReviewComment.target_id == mat[0].id)).decision == "accept"


def test_drawn_diagrams_are_kept_as_pictures_without_their_scripts():
    page = coursepage.parse('<div class="concept"><h2 data-s="1.1 X">1.1 X</h2><p>See the curve.</p><figure><svg viewbox="0 0 10 10" onload="alert(1)">'
                            '<path d="M0 0L10 10"/><text>y = x</text></svg><figcaption>Line</figcaption></figure>'
                            '<img src="https://example.org/a.png"><img alt="Bars" src="data:image/png;base64,AAAA"></div>')
    figs = [b for b in page["sections"]["1.1 X"]["blocks"] if b["kind"] == "figure"]
    assert len(figs) == 2 and figs[1] == {"kind": "figure", "src": "data:image/png;base64,AAAA", "caption": "Bars"}
    from urllib.parse import unquote
    svg = unquote(figs[0]["src"].split(",", 1)[1])
    assert 'viewBox="0 0 10 10"' in svg and "onload" not in svg and 'xmlns="http://www.w3.org/2000/svg"' in svg and "<path" in svg

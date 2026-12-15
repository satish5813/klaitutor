"""Topic material from the course page itself: sections parsed in order, notes/slides/questions saved with no model, LaTeX made readable."""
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


def test_parse_keeps_blocks_in_order_and_makes_formulas_readable():
    page = coursepage.parse(PAGE)
    s = page["sections"]["1.1 Driver decomposition"]
    assert s["big_idea"].startswith("Growth rates") and s["analogy"].startswith("Compound interest")
    assert s["case"]["industry"] == "Retail" and s["case"]["illustrative"] and s["case"]["decision"] == "Fix traffic first."
    assert s["ask"] == ["Which driver moved?"]
    kinds = [b["kind"] for b in s["blocks"]]
    assert kinds == ["p", "formula", "code", "worked"]
    assert s["blocks"][0]["text"] == "For revenue R = C × A the logs add:" and s["blocks"][1]["text"] == "ln R₁/R₀ = ln C₁/C₀ + ln A₁/A₀"
    assert s["blocks"][2]["code"] == "print(1 < 2)" and s["blocks"][2]["flow"] == ["Compare", "Print"] and s["blocks"][2]["output"] == "True"
    assert s["checks"] == [{"stem": "Customers +20%, AOV +10%. Revenue growth?", "options": ["30%", "32%"], "answer": 1, "why": "1.2 × 1.1 = 1.32."}]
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

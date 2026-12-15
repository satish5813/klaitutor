"""Level ladder (ladder-v1): exam level by level, stop, prerequisite check, retake from the stopped level, teacher marks written answers."""
from sqlalchemy import select

from app.models import Item, KnowledgeEdge, KnowledgeNode, Rubric, Tenant
from tests import factory as f
from tests.conftest import as_user
from tests.test_15_map import world

API = "/api/v1"


def _mcq(v, ext, node, btl, needs=()):
    return Item(tenant_id=v.tenant_id, version_id=v.id, external_id=ext, type="mcq", knowledge_ids=[node], btl=btl, difficulty=min(btl, 5),
                status="approved", mode="both", stem={"text": f"Question {ext}", "options": ["right", "wrong"]},
                scoring={"key": [0], "solution": "The first.", "needs": list(needs)})


def _setup(db):
    o, v, stu = world(db)
    concepts = [n.external_id for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept"))]
    topic, pre = concepts[-1], concepts[0]
    for it in db.scalars(select(Item).where(Item.version_id == v.id)):
        it.status = "rejected"  # only this test's questions
    db.add(KnowledgeEdge(tenant_id=v.tenant_id, version_id=v.id, source_id=pre, target_id=topic, type="requires", status="approved", evidence="test"))
    db.add_all([_mcq(v, "L2a", topic, 2), _mcq(v, "L2b", topic, 2), _mcq(v, "L3a", topic, 3, [pre]), _mcq(v, "L3b", topic, 3, [pre]),
                _mcq(v, "P1", pre, 2), _mcq(v, "P2", pre, 2)])
    db.add(Rubric(tenant_id=v.tenant_id, version_id=v.id, external_id="R1", title="Case rubric",
                  criteria=[{"id": "c1", "text": "Critique", "max": 4}, {"id": "c2", "text": "Rebuild", "max": 6}]))
    db.add(Item(tenant_id=v.tenant_id, version_id=v.id, external_id="L4w", type="case", knowledge_ids=[topic], btl=4, difficulty=4, marks=10,
                status="approved", mode="both", rubric_id="R1", stem={"text": "Critique and rebuild the tree."}, scoring={"solution": "Model answer."}))
    fac = f.user(db, db.get(Tenant, stu.tenant_id), "fac@a.example.org", "faculty", offering=o)
    db.commit()
    return o, topic, pre, fac


def _run(c, att, answers):
    """Answer the questions on screen: answers maps external id → option index or text."""
    while att.get("question"):
        q = att["question"]
        a = answers[q["external_id"]]
        att = c.post(f"{API}/attempts/{att['id']}/responses", json={"item_id": q["id"], "answer": {"value": a}}).json()
    return c.post(f"{API}/attempts/{att['id']}/finish").json()


def test_ladder_stops_checks_prerequisites_and_resumes(db):
    o, topic, pre, _ = _setup(db)
    c = as_user("stu@a.example.org")
    url = f"{API}/ladder?offering_id={o.id}&node={topic}"
    ov = c.get(url).json()
    assert ov["step"] == "start" and [lv["btl"] for lv in ov["levels"]] == [2, 3, 4] and ov["levels"][2]["written"] == 1

    att = c.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "ladder"}).json()
    assert att["question"]["purpose"] == "Level 2: Understand" and att["progress"]["max"] == 5
    res = _run(c, att, {"L2a": [0], "L2b": [0], "L3a": [1], "L3b": [1]})["result"]
    assert res["verdict"] == "failed" and res["stopped_at"] == 3
    assert [(lv["btl"], lv["status"]) for lv in res["levels"]] == [(2, "passed"), (3, "failed"), (4, "not_reached")]
    assert [s["node"] for s in res["study"]] == [topic, pre]

    ov = c.get(url).json()
    assert ov["step"] == "prereq_check" and ov["targets"] == [pre]
    chk = c.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "ladder", "mode": "prereq"}).json()
    assert chk["question"]["purpose"] == "Prerequisite check"
    pr = _run(c, chk, {"P1": [0], "P2": [1]})["result"]
    assert pr["verdict"] == "revise" and pr["revise"] == [pre]  # 1 of 2 is below two thirds: read again, check again
    assert c.get(url).json()["step"] == "prereq_check"
    chk = c.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "ladder", "mode": "prereq"}).json()
    assert _run(c, chk, {"P1": [0], "P2": [0]})["result"]["verdict"] == "ready"
    assert c.get(url).json()["step"] == "retake"

    att = c.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "ladder"}).json()
    assert att["question"]["purpose"].startswith("Level 3")  # level 2 stays passed
    res = _run(c, att, {"L3a": [0], "L3b": [0], "L4w": "Revenue and costs overlap with competition; rebuild by identity."})["result"]
    assert res["verdict"] == "awaiting_marking" and c.get(url).json()["step"] == "wait"

    fc = as_user("fac@a.example.org")
    waiting = fc.get(f"{API}/faculty/offerings/{o.id}/written-answers").json()
    assert len(waiting) == 1 and waiting[0]["level"] == 4 and [x["id"] for x in waiting[0]["criteria"]] == ["c1", "c2"]
    rid = waiting[0]["id"]
    assert c.put(f"{API}/faculty/responses/{rid}/mark", json={"criteria": [{"id": "c1", "score": 4}, {"id": "c2", "score": 6}]}).status_code == 404
    assert fc.put(f"{API}/faculty/responses/{rid}/mark", json={"criteria": [{"id": "c1", "score": 9}, {"id": "c2", "score": 1}]}).status_code == 422
    assert fc.put(f"{API}/faculty/responses/{rid}/mark", json={"criteria": [{"id": "c1", "score": 1}]}).status_code == 422
    m = fc.put(f"{API}/faculty/responses/{rid}/mark", json={"criteria": [{"id": "c1", "score": 3}, {"id": "c2", "score": 4}]}).json()
    assert m["correct"] is True and m["marking"]["total"] == 7  # 70% passes at 60%
    ov = c.get(url).json()
    assert ov["step"] == "done" and all(lv["passed"] for lv in ov["levels"])
    assert fc.get(f"{API}/faculty/offerings/{o.id}/written-answers").json() == []


def test_prerequisite_without_questions_sends_learner_to_read(db):
    o, topic, pre, _ = _setup(db)
    for it in db.scalars(select(Item).where(Item.knowledge_ids.contains([pre]))):
        it.status = "rejected"
    for it in db.scalars(select(Item).where(Item.external_id.in_(["L3a", "L3b"]))):
        it.scoring = {**it.scoring, "needs": []}  # no named needs: the course map's prerequisite links are used
    db.commit()
    c = as_user("stu@a.example.org")
    att = c.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "ladder"}).json()
    _run(c, att, {"L2a": [0], "L2b": [0], "L3a": [1], "L3b": [1]})
    ov = c.get(f"{API}/ladder?offering_id={o.id}&node={topic}").json()
    assert ov["step"] == "read_prereqs" and pre in ov["targets"] and ov["names"][pre]
    r = c.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "ladder", "mode": "prereq"})
    assert r.status_code == 409
    att = c.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": topic, "kind": "ladder"}).json()
    assert att["question"]["purpose"].startswith("Level 3")

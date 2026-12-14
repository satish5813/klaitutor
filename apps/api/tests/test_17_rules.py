"""Step 17 · rule engine: pure policy, academic vs mastery, readiness, boundaries, replay."""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app import policy
from app.models import Attempt, Blueprint, Decision, Item, KnowledgeState, Response
from tests.conftest import as_user
from tests.test_16_diagnostics import world

API = "/api/v1"
NOW = datetime(2026, 6, 1, tzinfo=UTC)


def ev(i, ok, dim="application", hinted=False, ctx="shop", tr=False, btl=3, at=NOW):
    return {"id": f"r{i}", "item": f"i{i}", "correct": ok, "dimension": dim, "hinted": hinted, "btl": btl, "context": ctx, "transfer": tr,
            "at": at.isoformat()}


def inp(**kw):
    return {"node": "N", "target_btl": 3, "prereqs": [], "now": NOW.isoformat(), "methods": ["row_simulation", "trace", "whiteboard"], "evidence": []} | kw


STRONG = [ev(1, True), ev(2, True, ctx="bank", tr=True), ev(3, True, "conceptual"), ev(4, True, "higher_reasoning"), ev(5, True, "explanation")]


# ---------------------------------------------------------------- pure policy
def test_missing_evidence_is_unknown_not_failure():
    d = policy.decide(inp())
    assert d["mastery"]["status"] == "unknown" and d["mastery"]["score"] is None and d["action"] == "probe" and d["reason"] == "no_evidence"
    pending = policy.decide(inp(evidence=[ev(1, None)]))
    assert pending["mastery"]["status"] == "unknown"  # waiting for a marker is not a zero
    partial = policy.decide(inp(evidence=[ev(1, True), ev(2, True, ctx="bank", tr=True)]))["mastery"]
    assert partial["dims"]["conceptual"] is None and partial["coverage"] < 100 and partial["score"] == 100 and partial["status"] == "developing"
    assert partial["missing"] == ["conceptual", "higher_reasoning", "explanation"]


def test_boundary_scores():
    cfg = {"applicable": ["application", "independence"], "weights": {"application": 50, "independence": 50}}
    at85 = [ev(i, i < 17, ctx="bank" if i == 0 else "shop", tr=i == 0) for i in range(20)]
    d85 = policy.decide(inp(evidence=at85, config=cfg))
    assert d85["mastery"]["score"] == 85 and d85["action"] == "advance"
    at80 = [ev(i, i < 16, ctx="bank" if i == 0 else "shop", tr=i == 0) for i in range(20)]
    assert policy.decide(inp(evidence=at80, config=cfg))["mastery"]["status"] != "verified"
    cfg2 = {"applicable": ["application", "conceptual"], "weights": {"conceptual": 75, "application": 25}}
    c75 = [ev(1, True, tr=True), ev(2, True, ctx="bank"), ev(3, True), ev(4, False)] + [ev(10 + i, True, "conceptual") for i in range(4)]
    d75 = policy.decide(inp(evidence=c75, config=cfg2))
    assert d75["mastery"]["dims"]["application"] == 75 and d75["action"] == "advance"
    c66 = [ev(1, True, tr=True), ev(2, True, ctx="bank"), ev(4, False)] + [ev(10 + i, True, "conceptual") for i in range(4)]
    d = policy.decide(inp(evidence=c66, config=cfg2))
    assert d["mastery"]["score"] >= 85 and d["mastery"]["status"] != "verified" and d["reason"] == "weak_application"  # critical dimension < 75


def test_mastery_needs_two_unaided_successes_and_transfer():
    assert policy.decide(inp(evidence=STRONG))["action"] == "advance"
    hinted = [{**e, "hinted": e["item"] in ("i1", "i2")} for e in STRONG]
    assert policy.decide(inp(evidence=hinted))["mastery"]["status"] != "verified"  # hinted correct answers are not independent mastery
    same_ctx = [{**e, "transfer": False, "context": "shop"} for e in STRONG]
    assert policy.decide(inp(evidence=same_ctx))["action"] == "practice_transfer"
    twice = [*STRONG, {**STRONG[0], "id": "again", "at": (NOW + timedelta(minutes=1)).isoformat(), "correct": False}]
    assert policy.decide(inp(evidence=twice))["mastery"]["dims"]["application"] == 50  # latest answer per item counts once


def test_prerequisites_stale_unassessed_and_gap():
    old = (NOW - timedelta(days=120)).isoformat()
    fresh = (NOW - timedelta(days=5)).isoformat()
    weak = [ev(1, True)]
    assert policy.decide(inp(evidence=weak, prereqs=[{"node": "P", "status": "verified", "last_evidence_at": old}]))["reason"] == "prerequisite_stale"
    assert policy.decide(inp(evidence=weak, prereqs=[{"node": "P", "status": "verified", "last_evidence_at": fresh}]))["action"] == "practice"
    assert policy.decide(inp(evidence=weak, prereqs=[{"node": "P", "status": "unknown"}]))["reason"] == "prerequisite_unassessed"
    gap = policy.decide(inp(evidence=weak, prereqs=[{"node": "P", "status": "support"}], return_node="N"))
    assert (gap["action"], gap["target"], gap["return_node"]) == ("remediate", "P", "N")
    assert policy.decide(inp(evidence=weak, prereqs=[{"node": "P", "status": "support"}], visited=["P"]))["action"] == "practice"  # no loops
    assert policy.decide(inp(evidence=STRONG, prereqs=[{"node": "P", "status": "unknown"}]))["action"] == "advance"


def test_errors_methods_help_and_exam():
    one = [ev(1, True), ev(2, False)]
    assert policy.decide(inp(evidence=one, consecutive_errors=1))["action"] == "hint"
    a = policy.decide(inp(evidence=one, consecutive_errors=2, recent_tags=["M-JOIN-FANOUT"]))
    b = policy.decide(inp(evidence=one, consecutive_errors=2, recent_tags=["M-JOIN-FANOUT"], last_method="row_simulation",
                          tag_methods={"M-JOIN-FANOUT": ["row_simulation", "whiteboard"]}))
    assert (a["method"], b["method"]) == ("row_simulation", "whiteboard")  # different last method → different suggestion
    three = policy.decide(inp(evidence=one, consecutive_errors=3, prereqs=[{"node": "P", "status": "developing"}]))
    assert (three["action"], three["probe_node"]) == ("probe", "P")
    assert policy.decide(inp(evidence=one, remediation_cycles=2))["action"] == "faculty_support"
    assert policy.decide(inp(evidence=STRONG, help=True))["action"] == "alternative"
    assert policy.decide(inp(evidence=one, help=True, exam_mode=True))["action"] == "hold"
    assert policy.decide(inp(evidence=one)) == policy.decide(inp(evidence=one))  # deterministic


# ---------------------------------------------------------------- through the API
def item(db, v, ext, node, dim, *, ctx="shop", tr=False, marks=1.0, typ="mcq"):
    it = Item(tenant_id=v.tenant_id, version_id=v.id, external_id=ext, type=typ, knowledge_ids=[node], btl=3, difficulty=2, dimension=dim, context=ctx,
              is_transfer=tr, mode="both", stem={"text": ext, "options": ["a", "b"]}, scoring={"key": [0]}, status="approved", marks=marks)
    db.add(it)
    db.flush()
    return it


def attempt(db, u, o, v, answers, *, kind="practice", bp=None, status="finished"):
    a = Attempt(tenant_id=v.tenant_id, user_id=u.id, offering_id=o.id, version_id=v.id, kind=kind, status=status, started_at=NOW, updated_at=NOW,
                state={}, blueprint_id=bp.id if bp else None, target_node=answers[0][0].knowledge_ids[0])
    db.add(a)
    db.flush()
    for k, (it, ok) in enumerate(answers):
        db.add(Response(tenant_id=v.tenant_id, attempt_id=a.id, user_id=u.id, version_id=v.id, item_id=it.id, item_revision=1, node_id=it.knowledge_ids[0],
                        answer={"value": [0 if ok else 1]}, correct=ok, btl=it.btl, is_transfer=it.is_transfer, context=it.context,
                        created_at=NOW + timedelta(seconds=k)))
    db.commit()
    return a


def bp(db, v, total):
    b = Blueprint(tenant_id=v.tenant_id, version_id=v.id, external_id=f"BP-{uuid.uuid4().hex[:6]}", title="Topic test", kind="topic", cells=[],
                  total_marks=total, settings={"pass_pct": 40})
    db.add(b)
    db.flush()
    return b


def test_high_mcq_weak_application_practises_after_pass(db):
    o, v, u = world(db)
    c = [item(db, v, f"C{i}", "F5", "conceptual") for i in range(4)]
    ap = [item(db, v, f"A{i}", "F5", "application") for i in range(2)]
    a = attempt(db, u["a"], o, v, [(x, True) for x in c] + [(x, False) for x in ap], bp=bp(db, v, 6))
    r = as_user("a@a.example.org").post(f"{API}/attempts/{a.id}/evaluate").json()
    assert r["academic"]["result"] == "pass" and r["academic"]["percent"] == 66.67
    f5 = r["nodes"][0]
    assert f5["node"] == "F5" and f5["action"] != "advance" and f5["mastery"]["dims"]["application"] == 0
    st = db.scalar(select(KnowledgeState).where(KnowledgeState.user_id == u["a"].id, KnowledgeState.node_id == "F5"))
    assert st.status != "verified"


def test_failed_test_preserves_strong_skill(db):
    o, v, u = world(db)
    strong = [item(db, v, "S1", "F5", "application"), item(db, v, "S2", "F5", "application", ctx="bank", tr=True),
              item(db, v, "S3", "F5", "conceptual"), item(db, v, "S4", "F5", "higher_reasoning"), item(db, v, "S5", "F5", "explanation")]
    weak = [item(db, v, f"W{i}", "F6", "application", marks=4) for i in range(5)]
    a = attempt(db, u["a"], o, v, [(x, True) for x in strong] + [(x, False) for x in weak], bp=bp(db, v, 25))
    cl = as_user("a@a.example.org")
    r = cl.post(f"{API}/attempts/{a.id}/evaluate").json()
    assert r["academic"]["result"] == "fail" and r["academic"]["percent"] == 20
    by = {n["node"]: n for n in r["nodes"]}
    assert by["F5"]["action"] == "advance" and by["F5"]["mastery"]["status"] == "verified" and by["F5"]["review_at"]
    assert by["F6"]["mastery"]["status"] == "support"
    states = {s.node_id: s.status for s in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == u["a"].id))}
    assert states == {"F5": "verified", "F6": "support"}
    n = db.scalar(select(func.count()).select_from(Decision))
    assert cl.post(f"{API}/attempts/{a.id}/evaluate").json() == r and db.scalar(select(func.count()).select_from(Decision)) == n  # idempotent
    d = cl.get(f"{API}/me/decisions/{by['F5']['decision_id']}").json()
    assert d["replay"]["matches"] is True and d["policy"] == "rules-v2" and len(d["evidence_ids"]) == 5
    assert "a@a.example.org" not in str(d["snapshot"]) and str(u["a"].id) not in str(d["snapshot"])
    assert r["outcomes"] == {}  # foundation items carry no CO: outcome evidence stays separate and empty


def test_exam_holds_tutoring_until_release(db):
    o, v, u = world(db)
    its = [item(db, v, f"E{i}", "F8", "application") for i in range(2)]
    a = attempt(db, u["a"], o, v, [(its[0], True), (its[1], False)], kind="exam")
    r = as_user("a@a.example.org").post(f"{API}/attempts/{a.id}/evaluate").json()
    assert r["nodes"][0]["action"] == "hold" and r["academic"] is None
    assert db.scalar(select(KnowledgeState).where(KnowledgeState.user_id == u["a"].id)) is None


def test_plan_enforces_readiness_on_server(db):
    o, v, u = world(db)
    db.add(KnowledgeState(tenant_id=v.tenant_id, user_id=u["a"].id, version_id=v.id, node_id="F4", status="support", evidence_count=2))
    db.commit()
    cl = as_user("a@a.example.org")
    plan = cl.get(f"{API}/me/plan", params={"offering_id": str(o.id), "node": "W3.1"}).json()
    assert plan["next"]["action"] == "remediate" and plan["next"]["target"] == "F4" and plan["next"]["return_node"] == "W3.1"
    assert plan["support"] == ["F4"]
    helped = cl.get(f"{API}/me/plan", params={"offering_id": str(o.id), "node": "W3.1", "help": True}).json()["next"]
    assert helped["action"] == "alternative" and helped["method"] and helped["asset_id"]
    assert db.scalar(select(func.count()).select_from(Decision)) == 0  # previews are not persisted


def test_rule_boundaries(db):
    o, v, u = world(db)
    its = [item(db, v, "B1", "F5", "application")]
    a = attempt(db, u["a"], o, v, [(its[0], True)])
    open_ = attempt(db, u["a"], o, v, [(its[0], True)], status="in_progress")
    me = as_user("a@a.example.org")
    assert me.post(f"{API}/attempts/{open_.id}/evaluate").json()["error"]["code"] == "attempt_open"
    d = me.post(f"{API}/attempts/{a.id}/evaluate").json()["nodes"][0]["decision_id"]
    for who in ("b@a.example.org", "staff@a.example.org", "x@b.example.org"):
        c = as_user(who)
        assert c.get(f"{API}/me/decisions/{d}").status_code == 404
        assert c.post(f"{API}/attempts/{a.id}/evaluate").status_code == 404
    assert as_user("x@b.example.org").get(f"{API}/me/plan", params={"offering_id": str(o.id)}).status_code == 404
    assert me.get(f"{API}/me/plan", params={"offering_id": str(o.id), "node": "NOPE"}).status_code == 404
    assert me.get(f"{API}/me/decisions/{uuid.uuid4()}").status_code == 404

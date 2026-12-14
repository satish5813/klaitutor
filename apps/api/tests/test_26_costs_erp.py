"""Step 26 · budget and management: shared caps under concurrency (provider, learner allowance), kill switch with
zero-cost fallback, unlimited practice at cap, labelled costs and statement reconciliation, allocation without double
counting, management metrics, ERP preview/conflicts and sync that never duplicates on retry."""
import threading
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select

from app import budget, erp
from app.config import settings
from app.db import SessionLocal
from app.models import (AuditLog, Budget, BudgetReservation, Course, Enrollment, ErpSync, ExternalRef, KnowledgeState, ModelUsage, Offering,
                        RoleAssignment, User)
from tests import factory as f
from tests.conftest import as_user
from tests.test_08_09_generation import _live
from tests.test_16_diagnostics import answer, world

API = "/api/v1"


def race(n, fn):
    ok, refused = [], []

    def worker(i):
        s = SessionLocal()
        try:
            fn(s, i)
            s.commit()
            ok.append(i)
        except budget.BudgetError:
            s.rollback()
            refused.append(i)
        finally:
            s.close()
    th = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    [x.start() for x in th]
    [x.join() for x in th]
    return ok, refused


def test_simultaneous_requests_cannot_exceed_shared_provider_or_learner_caps(db):
    t = f.tenant(db)
    u = f.user(db, t, "s@a.example.org")
    db.add_all([Budget(tenant_id=t.id, scope="global", cap_paise=100_000), Budget(tenant_id=t.id, scope="provider", scope_ref="gemini", cap_paise=100),
                Budget(tenant_id=t.id, scope="learner_allowance", cap_paise=50)])
    db.commit()
    ok, refused = race(10, lambda s, i: budget.reserve(s, t.id, 30, f"p{i}", "t", provider="gemini"))
    assert len(ok) == 3 and len(refused) == 7
    ok, refused = race(8, lambda s, i: budget.reserve(s, t.id, 20, f"u{i}", "t", provider="openai", user_id=u.id))
    assert len(ok) == 2 and len(refused) == 6  # one learner's allowance is shared by all of that learner's requests
    other = f.user(db, t, "s2@a.example.org")
    db.commit()
    assert budget.reserve(db, t.id, 20, "other", "t", provider="openai", user_id=other.id)  # another learner has their own allowance
    used = db.scalar(select(func.sum(BudgetReservation.reserved_paise)).where(BudgetReservation.provider == "gemini"))
    assert used == 90
    gem = db.scalar(select(Budget).where(Budget.scope == "provider"))
    gem.kill_switch = True
    db.commit()
    try:
        budget.reserve(db, t.id, 1, "killed", "t", provider="gemini")
        raise AssertionError("kill switch ignored")
    except budget.BudgetError as e:
        assert e.code == "kill_switch"
    assert budget.reserve(db, t.id, 1, "openai-ok", "t", provider="openai")  # only the switched-off provider stops


def test_exhausted_budget_still_permits_unlimited_practice_and_falls_back_without_calls(db, monkeypatch):
    o, v, u = world(db)
    from app.models import Tenant
    calls = _live(db, monkeypatch, db.get(Tenant, o.tenant_id), cap=0)
    cl = as_user("a@a.example.org")
    for _ in range(6):
        a = cl.post(f"{API}/attempts", json={"offering_id": str(o.id), "node_id": "W3.1", "kind": "practice"})
        assert a.status_code in (200, 201), a.text
        q = a.json()["question"]
        r = cl.post(f"{API}/attempts/{a.json()['id']}/responses", json={"item_id": q["id"], "answer": answer(db, q, True)})
        assert r.status_code == 200
    d = cl.post(f"{API}/doubts", json={"offering_id": str(o.id), "node_id": "W3.1", "question": "Why does a LEFT JOIN keep customers without orders?"})
    assert d.status_code in (200, 201) and d.json()["messages"][-1]["source"] in ("faq", "notes", "none")
    assert calls == [] and db.scalar(select(func.count()).select_from(BudgetReservation)) == 0  # zero-cost fallback, nothing reserved


def costs_world(db):
    o, v, u = world(db)
    t = o.tenant_id
    o2 = f.offering(db, _tenant(db, t), code="C2")
    o2.course_id = o.course_id  # a second section of the same course
    f.enroll(db, u["a"], o2)
    f.user(db, _tenant(db, t), "admin@a.example.org", role="admin")
    f.user(db, _tenant(db, t), "aud@a.example.org", role="auditor")
    f.user(db, _tenant(db, t), "fac@a.example.org", role="faculty", offering=o)
    g = Budget(tenant_id=t, scope="global", cap_paise=100_000)
    db.add(g)
    db.flush()

    def usage(cost, provider="gemini", user=None, status="settled", basis="provider_usage", outcome="ok"):
        r = BudgetReservation(tenant_id=t, budget_id=g.id, course_id=o.course_id, idempotency_key=str(uuid.uuid4()), reserved_paise=int(Decimal(cost)) + 50,
                              provider=provider, user_id=user, status=status, basis=basis, actual_paise=Decimal(cost) if status == "settled" else None)
        db.add(r)
        db.flush()
        m = ModelUsage(tenant_id=t, provider=provider, model="m", provider_request_id=str(uuid.uuid4()), template="write", template_version="v1",
                       course_id=o.course_id, reservation_id=r.id, user_id=user, outcome=outcome,
                       cost_paise=Decimal(cost) if status == "settled" else Decimal(0))
        db.add(m)
        return r
    usage("900.5")  # shared course creation
    usage("300", user=u["b"].id)  # learner-direct (a doubt)
    stuck = usage("0", status="unknown", basis="", outcome="unknown")
    db.add(ModelUsage(tenant_id=t, provider="fixture", model="fixture", provider_request_id="fx-1", template="write", template_version="v1",
                      course_id=o.course_id))
    db.commit()
    return o, u, stuck


def _tenant(db, tid):
    from app.models import Tenant
    return db.get(Tenant, tid)


def test_costs_are_labelled_allocated_once_and_reconciled(db):
    o, u, stuck = costs_world(db)
    adm = as_user("admin@a.example.org")
    c = adm.get(f"{API}/admin/costs").json()
    gem = next(p for p in c["providers"] if p["provider"] == "gemini")
    assert gem["unverified_paise"] == "1200.50" and gem["verified_paise"] == "0.00" and gem["estimated_paise"] == "0.00"
    assert next(p for p in c["providers"] if p["provider"] == "fixture")["fixture_paise"] == "0.00"
    assert [a["id"] for a in c["attention"]] == [str(stuck.id)]
    course = next(x for x in c["courses"] if x["course_id"] == str(o.course_id))
    assert (course["shared_paise"], course["learner_paise"], course["beneficiaries"], course["shared_per_learner_paise"]) == ("900.50", "300.00", 3, "300.17")
    a = next(x for x in c["learners"] if x["learner"] == u["a"].display_name)
    assert a["shared_paise"] == "300.17"  # enrolled in two sections of one course: allocated once, not twice
    b = next(x for x in c["learners"] if x["learner"] == u["b"].display_name)
    assert (b["direct_paise"], b["total_paise"]) == ("300.00", "600.17")

    assert adm.post(f"{API}/admin/reservations/{stuck.id}/reconcile", json={"note": "provider never answered"}).json()["basis"] == "upper_bound"
    assert adm.post(f"{API}/admin/reservations/{stuck.id}/reconcile", json={"note": "again"}).status_code == 409
    c = adm.get(f"{API}/admin/costs").json()
    gem = next(p for p in c["providers"] if p["provider"] == "gemini")
    assert gem["estimated_paise"] == "50.00" and gem["unverified_paise"] == "1200.50" and c["attention"] == []

    month = datetime.now(UTC).strftime("%Y-%m")
    bad = adm.post(f"{API}/admin/statements", json={"provider": "gemini", "period": month, "amount_paise": "2000", "reference": "INV-1"}).json()
    assert bad["status"] == "mismatch" and bad["ledger_paise"] == "1250.50"
    assert next(p for p in adm.get(f"{API}/admin/costs").json()["providers"] if p["provider"] == "gemini")["verified_paise"] == "0.00"
    good = adm.post(f"{API}/admin/statements", json={"provider": "gemini", "period": month, "amount_paise": "1251", "reference": "INV-2"}).json()
    assert good["status"] == "matched"
    assert adm.post(f"{API}/admin/statements", json={"provider": "gemini", "period": month, "amount_paise": "1251", "reference": "INV-2"}).status_code == 409
    gem = next(p for p in adm.get(f"{API}/admin/costs").json()["providers"] if p["provider"] == "gemini")
    assert gem["verified_paise"] == "1200.50" and gem["estimated_paise"] == "50.00"  # estimated stays labelled even when a statement matches
    acts = set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("budget.%"))))
    assert {"budget.reconcile", "budget.statement"} <= acts


def test_budget_controls_are_admin_only_validated_and_audited(db):
    o, u, _ = costs_world(db)
    adm = as_user("admin@a.example.org")
    r = adm.put(f"{API}/admin/budgets", json={"scope": "provider", "scope_ref": "gemini", "cap_paise": 5000, "kill_switch": True}).json()
    assert r["kill_switch"] is True and r["scope_ref"] == "gemini"
    assert adm.put(f"{API}/admin/budgets", json={"scope": "provider", "scope_ref": "acme", "cap_paise": 1}).json()["error"]["code"] == "bad_scope_ref"
    other = Course(tenant_id=f.tenant(db, "uni-c").id, code="X", title="X")
    db.add(other)
    db.commit()
    assert adm.put(f"{API}/admin/budgets", json={"scope": "course", "scope_ref": str(other.id), "cap_paise": 1}).status_code == 404
    assert adm.put(f"{API}/admin/budgets", json={"scope": "course", "scope_ref": str(o.course_id), "cap_paise": 1000}).status_code == 200
    for who in ("aud@a.example.org", "fac@a.example.org", "a@a.example.org"):
        assert as_user(who).put(f"{API}/admin/budgets", json={"scope": "global", "cap_paise": 1}).status_code == 403
    assert as_user("aud@a.example.org").get(f"{API}/admin/costs").status_code == 200
    assert as_user("aud@a.example.org").get(f"{API}/management").status_code == 200
    for who in ("fac@a.example.org", "a@a.example.org"):
        assert as_user(who).get(f"{API}/admin/costs").status_code == 403
        assert as_user(who).get(f"{API}/management").status_code == 403
    assert as_user("x@b.example.org").get(f"{API}/admin/costs").status_code == 403
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "budget.update")) == 2


def test_management_reports_spend_per_verified_skill_reuse_and_backlog(db):
    o, u, _ = costs_world(db)
    for k in "ab":
        db.add(KnowledgeState(tenant_id=o.tenant_id, user_id=u[k].id, version_id=o.current_version_id, node_id="W3.1", status="verified", evidence_count=3))
    db.commit()
    cl = as_user("a@a.example.org")
    cl.post(f"{API}/doubts", json={"offering_id": str(o.id), "node_id": None, "question": "What is the capital of Mongolia?"})
    m = as_user("admin@a.example.org").get(f"{API}/management").json()
    assert m["learners"] == 3 and m["spend"]["actual_paise"] == "1200.50" and m["spend"]["verified_skills"] == 2
    assert m["spend"]["per_verified_skill_paise"] == "600.25" and m["spend"]["per_learner_paise"] == "400.17"
    assert m["spend"]["unverified_paise"] == "1200.50" and "unverified" in m["spend"]["note"]
    assert m["reuse"]["sent_to_faculty"] == 1 and m["backlog"]["doubts_waiting"] == 1
    assert set(m["retention"]) == {"schedules", "due_now", "overdue_week", "reminders_30d"} and "assumption" in m["planning"]["note"]


FEED = {
    "people": [
        {"id": "S1", "name": "Learner One", "email": "a@a.example.org"},
        {"id": "S2", "name": "New Learner", "email": "new@a.example.org"},
        {"id": "S3", "name": "Dup", "email": "new@a.example.org"},
        {"id": "S4", "name": "Elsewhere", "email": "x@b.example.org"},
        {"id": "S5", "name": "Bad", "email": "nope"},
        {"id": "F1", "name": "Teacher", "email": "teach@a.example.org", "kind": "faculty"},
    ],
    "enrolments": [{"person": "S1", "offering": "OFF-C1"}, {"person": "S2", "offering": "OFF-C1"}, {"person": "S2", "offering": "MISSING"}],
    "teaching": [{"person": "F1", "offering": "OFF-C1"}, {"person": "S2", "offering": "OFF-C1"}],
}


def test_erp_preview_reports_conflicts_and_sync_never_duplicates(db):
    o, u, _ = costs_world(db)
    assert o.external_id == "OFF-C1"
    adm, co = as_user("admin@a.example.org"), as_user("staff@a.example.org")
    pv = co.post(f"{API}/integrations/erp/preview", json={"feed": FEED}).json()
    assert pv["source"] == "upload" and pv["counts"] == {"create": 4, "link": 1, "update": 0, "unchanged": 1, "conflict": 5}
    reasons = sorted(c["reason"].split(" ")[0] for c in pv["conflicts"])
    assert reasons == ["Email", "Email", "Offering", "Only", "This"]
    assert {x["learner"] for x in pv["not_in_feed"]} == {u["b"].display_name, u["c"].display_name}  # reported, never removed
    assert co.post(f"{API}/integrations/erp/sync", json={"feed": FEED, "feed_hash": pv["feed_hash"]}).status_code == 403
    assert as_user("a@a.example.org").post(f"{API}/integrations/erp/preview", json={"feed": FEED}).status_code == 403
    changed = {**FEED, "people": FEED["people"][:2]}
    assert adm.post(f"{API}/integrations/erp/sync", json={"feed": changed, "feed_hash": pv["feed_hash"]}).json()["error"]["code"] == "feed_changed"

    s1 = adm.post(f"{API}/integrations/erp/sync", json={"feed": FEED, "feed_hash": pv["feed_hash"]}).json()
    s2 = adm.post(f"{API}/integrations/erp/sync", json={"feed": FEED, "feed_hash": pv["feed_hash"]}).json()
    assert s1["replayed"] is False and s2["replayed"] is True and s1["id"] == s2["id"]
    new = db.scalar(select(User).where(User.email == "new@a.example.org"))
    assert new and new.display_name == "New Learner" and new.is_demo is False and new.password_hash is None
    assert db.scalar(select(func.count()).select_from(Enrollment).where(Enrollment.offering_id == o.id)) == 4
    assert db.scalar(select(func.count()).select_from(RoleAssignment).where(RoleAssignment.offering_id == o.id, RoleAssignment.role == "faculty")) == 2
    assert db.scalar(select(func.count()).select_from(Enrollment).where(Enrollment.user_id == u["b"].id, Enrollment.status == "active")) == 1

    again = co.post(f"{API}/integrations/erp/preview", json={"feed": FEED}).json()  # nothing left to do: same feed, now all unchanged
    assert again["counts"]["create"] == 0 and again["counts"]["link"] == 0 and again["counts"]["unchanged"] == 6
    renamed = {**FEED, "people": [{**FEED["people"][1], "name": "New Learner Renamed"}, *FEED["people"][2:]]}
    pv2 = co.post(f"{API}/integrations/erp/preview", json={"feed": renamed}).json()
    assert pv2["counts"]["update"] == 1
    refs = db.scalar(select(func.count()).select_from(ExternalRef))
    ok = []

    def retry(i):  # a retried request racing the first one: one applies, the other replays
        s = SessionLocal()
        try:
            run, replayed = erp.apply(s, o.tenant_id, erp.Feed.model_validate(renamed), "upload", pv2["feed_hash"], u["a"].id)
            s.commit()
            ok.append(replayed)
        finally:
            s.close()
    th = [threading.Thread(target=retry, args=(i,)) for i in range(4)]
    [x.start() for x in th]
    [x.join() for x in th]
    assert sorted(ok) == [False, True, True, True]
    assert db.scalar(select(func.count()).select_from(ExternalRef)) == refs and db.scalar(select(func.count()).select_from(ErpSync)) == 2
    db.expire_all()
    assert db.get(User, new.id).display_name == "New Learner Renamed"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "erp.sync")) == 1  # replays are not new syncs


def test_erp_status_never_claims_a_connection_and_fixture_marks_demo(db, monkeypatch):
    costs_world(db)
    adm = as_user("admin@a.example.org")
    st = adm.get(f"{API}/integrations/erp").json()
    assert st["status"]["provider"] == "none" and st["status"]["available"] is False and st["writes_to_erp"] is False
    assert adm.post(f"{API}/integrations/erp/preview", json={}).json()["error"]["code"] == "erp_unavailable"
    monkeypatch.setattr(settings, "erp_provider", "fixture")
    assert "not a real ERP" in adm.get(f"{API}/integrations/erp").json()["status"]["label"]
    pv = adm.post(f"{API}/integrations/erp/preview", json={}).json()
    assert pv["source"] == "fixture" and pv["counts"]["conflict"] >= 3
    adm.post(f"{API}/integrations/erp/sync", json={"feed_hash": pv["feed_hash"]})
    created = list(db.scalars(select(User).where(User.email.like("%@demo.example.org"))))
    assert created and all(x.is_demo for x in created)
    assert not db.scalar(select(Offering).where(Offering.external_id == "NO-SUCH-OFFERING-2026-B"))

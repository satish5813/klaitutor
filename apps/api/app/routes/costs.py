"""Step 26 · budget and management. Read: admin, coordinator, auditor. Writes (caps, kill switches, reconciliation,
statements): admin only, audited. Money is paise; actual cost stays high precision and is rounded only for display.

Every cost carries a label: fixture (local test, no spend), estimated (outcome unknown, settled at the reserved upper
bound), verified (a matching provider statement covers its provider and month) or unverified (everything else)."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session

from app import budget
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import (Asset, AuditLog, Budget, BudgetReservation, Build, Course, CourseVersion, Doubt, Enrollment, Incident, Intervention,
                        KnowledgeState, ModelUsage, Offering, ProviderStatement, Reminder, ReviewSchedule, Submission, User, VivaSession)
from app.security import Principal, audit, require

router = APIRouter(tags=["costs"])
read = require("admin", "coordinator", "auditor")
PROVIDERS = ("gemini", "openai", "speech")
PLANNING = {"per_learner_year_paise": 50000, "note": "Planning hypothesis from COST.md (₹500 per learner per year across all courses, "
            "excluding salaries and academic review). An assumption to verify, not a unit price."}


def _now():
    return datetime.now(UTC)


def _month(col):
    return func.to_char(func.timezone(literal_column("'UTC'"), col), literal_column("'YYYY-MM'"))  # literals: GROUP BY must match


def _labelled(db: Session, tid) -> list[dict]:
    """Spend by provider and month, split by label."""
    matched = {(s.provider, s.period) for s in db.scalars(select(ProviderStatement).where(ProviderStatement.tenant_id == tid,
                                                                                          ProviderStatement.status == "matched"))}
    rows = db.execute(select(ModelUsage.provider, _month(ModelUsage.created_at), BudgetReservation.basis, ModelUsage.outcome,
                             func.count(), func.coalesce(func.sum(ModelUsage.cost_paise), 0))
                      .outerjoin(BudgetReservation, BudgetReservation.id == ModelUsage.reservation_id)
                      .where(ModelUsage.tenant_id == tid).group_by(ModelUsage.provider, _month(ModelUsage.created_at), BudgetReservation.basis,
                                                                   ModelUsage.outcome)).all()
    out = []
    for prov, month, basis, outcome, n, paise in rows:
        if prov == "fixture":
            label = "fixture"
        elif basis == "upper_bound" or outcome == "unknown":
            label = "estimated"
        elif (prov, month) in matched:
            label = "verified"
        else:
            label = "unverified"
        out.append({"provider": prov, "month": month, "label": label, "calls": n, "paise": Decimal(paise)})
    return out


def _beneficiaries(db: Session, tid) -> dict:
    """Distinct active learners per course across all its offerings: shared course cost is split once per person."""
    rows = db.execute(select(Offering.course_id, Enrollment.user_id).join(Enrollment, Enrollment.offering_id == Offering.id)
                      .where(Offering.tenant_id == tid, Enrollment.status == "active").distinct()).all()
    out: dict = {}
    for cid, uid in rows:
        out.setdefault(cid, set()).add(uid)
    return out


def _dec(x) -> str:
    return str(Decimal(x).quantize(Decimal("0.01")))


@router.get("/admin/costs")
def costs(db: Session = Depends(get_db), p: Principal = Depends(read)):
    tid = p.tenant_id
    labelled = _labelled(db, tid)
    by_provider: dict = {}
    for r in labelled:
        d = by_provider.setdefault(r["provider"], {"provider": r["provider"], "calls": 0, "actual_paise": Decimal(0),
                                                   **{f"{k}_paise": Decimal(0) for k in ("verified", "unverified", "estimated", "fixture")}})
        d["calls"] += r["calls"]
        d["actual_paise"] += r["paise"]
        d[f"{r['label']}_paise"] += r["paise"]
    reserved = dict(db.execute(select(BudgetReservation.provider, func.sum(BudgetReservation.reserved_paise))
                               .where(BudgetReservation.tenant_id == tid, BudgetReservation.status.in_(("settled", "unknown")))
                               .group_by(BudgetReservation.provider)).all())
    providers = [{**{k: (_dec(v) if isinstance(v, Decimal) else v) for k, v in d.items()}, "estimate_paise": str(reserved.get(d["provider"], 0))}
                 for d in by_provider.values()]

    courses = {c.id: c for c in db.scalars(select(Course).where(Course.tenant_id == tid))}
    planned: dict = {}
    for b, cid in db.execute(select(Build, CourseVersion.course_id).join(CourseVersion, CourseVersion.id == Build.version_id).where(Build.tenant_id == tid)):
        cp = (b.estimate or {}).get("cost_paise")
        planned[cid] = planned.get(cid, Decimal(0)) + (Decimal(cp) if cp not in (None, "") else Decimal(0))
    actual_course = {cid: (Decimal(shared), Decimal(direct)) for cid, shared, direct in db.execute(
        select(ModelUsage.course_id, func.coalesce(func.sum(ModelUsage.cost_paise).filter(ModelUsage.user_id.is_(None)), 0),
               func.coalesce(func.sum(ModelUsage.cost_paise).filter(ModelUsage.user_id.is_not(None)), 0))
        .where(ModelUsage.tenant_id == tid, ModelUsage.course_id.is_not(None)).group_by(ModelUsage.course_id))}
    ben = _beneficiaries(db, tid)
    by_course = []
    for cid, c in courses.items():
        shared, direct = actual_course.get(cid, (Decimal(0), Decimal(0)))
        n = len(ben.get(cid, ()))
        by_course.append({"course_id": str(cid), "code": c.code, "title": c.title, "planned_paise": _dec(planned.get(cid, 0)),
                          "shared_paise": _dec(shared), "learner_paise": _dec(direct), "actual_paise": _dec(shared + direct), "beneficiaries": n,
                          "shared_per_learner_paise": _dec(shared / n) if n else None})

    direct = dict(db.execute(select(ModelUsage.user_id, func.sum(ModelUsage.cost_paise)).where(ModelUsage.tenant_id == tid, ModelUsage.user_id.is_not(None))
                             .group_by(ModelUsage.user_id)).all())
    allowance = db.scalar(select(Budget).where(Budget.tenant_id == tid, Budget.scope == "learner_allowance"))
    learners = []
    users = {u.id: u for u in db.scalars(select(User).where(User.tenant_id == tid, User.id.in_({u for s in ben.values() for u in s} | set(direct))))}
    for uid, u in users.items():
        share = sum((actual_course.get(cid, (Decimal(0),))[0] / len(s) for cid, s in ben.items() if uid in s), Decimal(0))
        own = Decimal(direct.get(uid, 0))
        learners.append({"user_id": str(uid), "learner": u.display_name, "direct_paise": _dec(own), "shared_paise": _dec(share),
                         "total_paise": _dec(own + share), "allowance_paise": allowance.cap_paise if allowance else None})
    learners.sort(key=lambda x: Decimal(x["total_paise"]), reverse=True)

    attention = db.scalars(select(BudgetReservation).where(BudgetReservation.tenant_id == tid, (BudgetReservation.status == "unknown") | (
        (BudgetReservation.status == "held") & (BudgetReservation.created_at < _now() - timedelta(hours=1)))).order_by(BudgetReservation.created_at))
    alerts = db.scalars(select(AuditLog).where(AuditLog.tenant_id == tid, AuditLog.action == "budget.alert").order_by(AuditLog.created_at.desc()).limit(50))
    stmts = db.scalars(select(ProviderStatement).where(ProviderStatement.tenant_id == tid).order_by(ProviderStatement.period.desc()))
    return {"labels": {"verified": "Matched to a provider statement", "unverified": "Ledger amount not yet matched to a provider statement",
                       "estimated": "Outcome unknown; counted at the reserved upper bound", "fixture": "Local test calls; no money spent"},
            "planning": PLANNING, "budgets": budget.summary(db, tid), "providers": providers, "provider_names": list(PROVIDERS),
            "courses": by_course, "learners": learners[:200], "learner_count": len(learners),
            "attention": [{"id": str(r.id), "status": r.status, "provider": r.provider, "purpose": r.purpose, "reserved_paise": r.reserved_paise,
                           "created_at": r.created_at.isoformat()} for r in attention],
            "alerts": [{"threshold": a.detail.get("threshold"), "scope": a.detail.get("scope"), "scope_ref": a.detail.get("scope_ref"),
                        "at": a.created_at.isoformat()} for a in alerts],
            "statements": [{"id": str(s.id), "provider": s.provider, "period": s.period, "amount_paise": _dec(s.amount_paise),
                            "ledger_paise": _dec(s.ledger_paise),
                            "difference_paise": _dec(s.amount_paise - s.ledger_paise), "reference": s.reference,
                            "status": s.status} for s in stmts]}


class BudgetIn(BaseModel):
    scope: str = Field(pattern="^(global|course|provider|learner_allowance)$")
    scope_ref: str = Field(default="", max_length=80)
    period: str = Field(default="2026-27", pattern=r"^\d{4}-\d{2}$")
    cap_paise: int = Field(ge=0, le=10**12)
    kill_switch: bool = False


@router.put("/admin/budgets")
def put_budget(body: BudgetIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    ref = body.scope_ref.strip()
    if body.scope in ("global", "learner_allowance"):
        ref = ""
    elif body.scope == "provider" and ref not in PROVIDERS:
        raise ApiError(422, "bad_scope_ref", f"Provider must be one of {', '.join(PROVIDERS)}")
    elif body.scope == "course":
        try:
            c = db.get(Course, uuid.UUID(ref))
        except ValueError:
            c = None
        if not c or c.tenant_id != p.tenant_id:
            raise not_found("course")
    b = db.scalar(select(Budget).where(Budget.tenant_id == p.tenant_id, Budget.scope == body.scope, Budget.scope_ref == ref, Budget.period == body.period)
                  .with_for_update())
    before = {"cap_paise": b.cap_paise, "kill_switch": b.kill_switch} if b else None
    if not b:
        b = Budget(tenant_id=p.tenant_id, scope=body.scope, scope_ref=ref, period=body.period, cap_paise=body.cap_paise, alerted=[])
        db.add(b)
        db.flush()
    b.cap_paise, b.kill_switch = body.cap_paise, body.kill_switch
    if body.scope != "learner_allowance":  # re-arm alerts that no longer apply after a cap change
        used = budget.committed_paise(db, b)
        b.alerted = [t for t in b.alerted if used * 100 >= b.cap_paise * t]
    audit(db, request, p, "budget.update", "budget", b.id, before=before, after=body.model_dump() | {"scope_ref": ref})
    db.commit()
    return next(x for x in budget.summary(db, p.tenant_id) if x["id"] == str(b.id))


class ReconcileIn(BaseModel):
    actual_paise: Decimal | None = Field(default=None, ge=0)
    note: str = Field(min_length=3, max_length=500)


@router.post("/admin/reservations/{rid}/reconcile")
def reconcile(rid: uuid.UUID, body: ReconcileIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    r = db.get(BudgetReservation, rid)
    if not r or r.tenant_id != p.tenant_id:
        raise not_found("reservation")
    if r.status not in ("unknown", "held"):
        raise ApiError(409, "not_open", "Only unknown or stuck reservations can be reconciled")
    if r.status == "held":
        budget.mark_unknown(r)
    budget.reconcile_unknown(db, r, body.actual_paise)
    for u in db.scalars(select(ModelUsage).where(ModelUsage.reservation_id == r.id, ModelUsage.outcome == "unknown")):
        u.cost_paise = r.actual_paise
    audit(db, request, p, "budget.reconcile", "budget_reservation", r.id, actual_paise=str(r.actual_paise), basis=r.basis, note=body.note)
    db.commit()
    return {"id": str(r.id), "status": r.status, "actual_paise": _dec(r.actual_paise), "basis": r.basis}


class StatementIn(BaseModel):
    provider: str = Field(pattern="^(gemini|openai|speech)$")
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    amount_paise: Decimal = Field(ge=0)
    reference: str = Field(min_length=3, max_length=200)


@router.post("/admin/statements", status_code=201)
def add_statement(body: StatementIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    ledger = Decimal(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_paise), 0)).where(
        ModelUsage.tenant_id == p.tenant_id, ModelUsage.provider == body.provider, _month(ModelUsage.created_at) == body.period)))
    tolerance = max(Decimal(100), body.amount_paise / 100)  # ₹1 or 1%, whichever is larger (rounding, FX on the invoice)
    if db.scalar(select(ProviderStatement).where(ProviderStatement.tenant_id == p.tenant_id, ProviderStatement.provider == body.provider,
                                                 ProviderStatement.period == body.period, ProviderStatement.reference == body.reference)):
        raise ApiError(409, "duplicate_statement", "This statement was already entered")
    s = ProviderStatement(tenant_id=p.tenant_id, **body.model_dump(), ledger_paise=ledger, created_by=p.id,
                          status="matched" if abs(body.amount_paise - ledger) <= tolerance else "mismatch")
    db.add(s)
    audit(db, request, p, "budget.statement", "provider_statement", "", **body.model_dump(mode="json"), ledger_paise=str(ledger), status=s.status)
    db.commit()
    return {"id": str(s.id), "status": s.status, "ledger_paise": _dec(ledger), "difference_paise": _dec(body.amount_paise - ledger)}


@router.get("/management")
def management(db: Session = Depends(get_db), p: Principal = Depends(read)):
    tid = p.tenant_id
    now = _now()
    labelled = _labelled(db, tid)
    spend = sum((r["paise"] for r in labelled), Decimal(0))
    unverified = sum((r["paise"] for r in labelled if r["label"] in ("unverified", "estimated")), Decimal(0))
    verified_skills = db.scalar(select(func.count()).select_from(KnowledgeState).where(KnowledgeState.tenant_id == tid,
                                                                                      KnowledgeState.status.in_(("verified", "revision"))))
    learners = db.scalar(select(func.count(func.distinct(Enrollment.user_id))).where(Enrollment.tenant_id == tid, Enrollment.status == "active"))
    sources: dict = {}
    for msgs in db.scalars(select(Doubt.messages).where(Doubt.tenant_id == tid)):
        for m in msgs:
            if m.get("role") == "tutor":
                sources[m.get("source")] = sources.get(m.get("source"), 0) + 1
    reused, generated = sources.get("faq", 0) + sources.get("notes", 0), sources.get("ai_draft", 0)
    cnt = lambda model, *w: db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tid, *w))  # noqa: E731
    interventions = {f"{k}:{s}": n for k, s, n in db.execute(select(Intervention.kind, Intervention.status, func.count()).where(
        Intervention.tenant_id == tid).group_by(Intervention.kind, Intervention.status))}
    return {
        "planning": PLANNING,
        "learners": learners,
        "spend": {"actual_paise": _dec(spend), "unverified_paise": _dec(unverified), "per_learner_paise": _dec(spend / learners) if learners else None,
                  "verified_skills": verified_skills, "per_verified_skill_paise": _dec(spend / verified_skills) if verified_skills else None,
                  "note": "Includes unverified ledger amounts until provider statements match." if unverified else ""},
        "reuse": {"answers_from_approved_material": reused, "answers_drafted_by_ai": generated, "sent_to_faculty": sources.get("none", 0),
                  "reusable_share_pct": round(reused * 100 / (reused + generated), 1) if reused + generated else None,
                  "approved_assets": cnt(Asset, Asset.status == "approved")},
        "backlog": {"doubts_waiting": cnt(Doubt, Doubt.status == "awaiting_faculty"), "submissions_to_grade": cnt(Submission, Submission.status == "submitted"),
                    "content_to_review": cnt(Asset, Asset.status == "needs_review"), "vivas_to_approve": cnt(VivaSession, VivaSession.status == "completed"),
                    "session_reviews_open": cnt(Incident, Incident.status.in_(("open", "appealed"))),
                    "interventions_open": cnt(Intervention, Intervention.status == "open")},
        "retention": {"schedules": cnt(ReviewSchedule), "due_now": cnt(ReviewSchedule, ReviewSchedule.due_at <= now),
                      "overdue_week": cnt(ReviewSchedule, ReviewSchedule.due_at <= now - timedelta(days=7)),
                      "reminders_30d": cnt(Reminder, Reminder.created_at >= now - timedelta(days=30))},
        "interventions": interventions,
    }

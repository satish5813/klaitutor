"""Budget reservation ledger. Integer paise for caps/reservations, high-precision Decimal for actual cost.

reserve() takes row locks on the applicable budgets so concurrent reservations serialise and never exceed a cap.
"""
import math
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Budget, BudgetReservation

ALERTS = (70, 90)


class BudgetError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _mine(b: Budget, course_id=None, user_id=None):
    """Which reservations count against a budget: global = all, course/provider by ref, learner allowance per learner."""
    R = BudgetReservation
    if b.scope == "course":
        return R.course_id == (course_id or uuid.UUID(b.scope_ref))
    if b.scope == "provider":
        return R.provider == b.scope_ref
    if b.scope == "learner_allowance":
        return R.user_id == user_id
    return R.budget_id == b.id


def committed_paise(db: Session, budget: Budget, course_id=None, user_id=None) -> Decimal:
    """Held and unknown reservations count at their upper bound; settled ones at actual cost."""
    q = select(BudgetReservation).where(BudgetReservation.tenant_id == budget.tenant_id,
                                        BudgetReservation.status.in_(("held", "unknown", "settled")), _mine(budget, course_id, user_id))
    total = Decimal(0)
    for r in db.scalars(q):
        total += Decimal(r.reserved_paise) if r.status != "settled" else (r.actual_paise or Decimal(0))
    return total


def _budgets(db: Session, tenant_id, course_id, provider: str, user_id) -> list[Budget]:
    cond = Budget.scope == "global"
    if course_id:
        cond = cond | ((Budget.scope == "course") & (Budget.scope_ref == str(course_id)))
    if provider:
        cond = cond | ((Budget.scope == "provider") & (Budget.scope_ref == provider))
    if user_id:
        cond = cond | (Budget.scope == "learner_allowance")
    return list(db.scalars(select(Budget).where(Budget.tenant_id == tenant_id, cond).order_by(Budget.id).with_for_update()))


def reserve(db: Session, tenant_id, amount: Decimal | int, key: str, purpose: str, course_id=None, job_id=None, provider: str = "",
            user_id=None) -> BudgetReservation:
    existing = db.scalar(select(BudgetReservation).where(BudgetReservation.idempotency_key == key))
    if existing:
        return existing
    budgets = _budgets(db, tenant_id, course_id, provider, user_id)
    glob = next((b for b in budgets if b.scope == "global"), None)
    if glob is None:
        raise BudgetError("no_budget", "No budget is configured; paid model calls stay disabled")
    paise = math.ceil(Decimal(amount))  # conservative reservation
    for b in budgets:
        if b.kill_switch:
            raise BudgetError("kill_switch", f"Model spending is switched off ({b.scope}{' ' + b.scope_ref if b.scope_ref else ''})")
        if committed_paise(db, b, course_id, user_id) + paise > b.cap_paise:
            raise BudgetError("budget_exhausted", "Budget cap reached; approved materials and the faculty queue remain available")
    r = BudgetReservation(tenant_id=tenant_id, budget_id=glob.id, course_id=course_id, idempotency_key=key, provider=provider,
                          user_id=user_id, reserved_paise=paise, purpose=purpose, job_id=job_id)
    db.add(r)
    db.flush()
    for b in budgets:
        if b.scope == "learner_allowance":
            continue  # one allowance row is shared by every learner: alerting it per learner would only fire once
        used = committed_paise(db, b, course_id, user_id)
        for pct in ALERTS:
            if used * 100 >= b.cap_paise * pct and pct not in b.alerted:
                b.alerted = [*b.alerted, pct]
                db.add(AuditLog(tenant_id=tenant_id, action="budget.alert", target_type="budget", target_id=str(b.id),
                                detail={"threshold": pct, "scope": b.scope, "scope_ref": b.scope_ref}))
    return r


def settle(r: BudgetReservation, actual: Decimal, basis: str = "provider_usage") -> None:
    r.actual_paise, r.status, r.basis = Decimal(actual), "settled", basis


def release(r: BudgetReservation) -> None:
    r.status = "released"


def mark_unknown(r: BudgetReservation) -> None:
    r.status = "unknown"


def reconcile_unknown(db: Session, r: BudgetReservation, actual: Decimal | None) -> None:
    """Resolve an unknown outcome before any retry: provider-reported cost if known, else the reserved upper bound."""
    if r.status == "unknown":
        settle(r, actual if actual is not None else Decimal(r.reserved_paise), "admin_entered" if actual is not None else "upper_bound")


def summary(db: Session, tenant_id) -> list[dict]:
    out = []
    for b in db.scalars(select(Budget).where(Budget.tenant_id == tenant_id).order_by(Budget.scope, Budget.scope_ref)):
        if b.scope == "learner_allowance":  # a per-learner cap: report the highest learner against it
            rows = db.execute(select(BudgetReservation.user_id).where(BudgetReservation.tenant_id == tenant_id, BudgetReservation.user_id.is_not(None))
                              .distinct()).scalars()
            used = max((committed_paise(db, b, None, u) for u in rows), default=Decimal(0))
            settled = used
        else:
            used = committed_paise(db, b)
            settled = db.scalar(select(func.coalesce(func.sum(BudgetReservation.actual_paise), 0)).where(
                BudgetReservation.tenant_id == tenant_id, BudgetReservation.status == "settled", _mine(b)))
        out.append({"id": str(b.id), "scope": b.scope, "scope_ref": b.scope_ref, "period": b.period, "cap_paise": b.cap_paise,
                    "committed_paise": str(used), "settled_paise": str(settled or 0), "alerted": b.alerted, "kill_switch": b.kill_switch,
                    "utilisation_pct": round(float(used) * 100 / b.cap_paise, 2) if b.cap_paise else 0})
    return out

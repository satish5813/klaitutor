"""Personal tutor model, server switch. Off by default (PERSONAL_MODELS). When the institution turns it on, a learner may agree; from then on their grounded
tutor answers are kept as training examples for a model of their own, and they can withdraw at any time, which deletes every kept example. This module only
collects and forgets. Training and serving a model per learner needs a server with the capacity for it (see STATUS.md) and is not run on a laptop."""
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import PersonalExample, PersonalModel

KEEP_MAX = 2000  # examples per learner


def enabled() -> bool:
    return settings.personal_models


def state(db: Session, user_id) -> dict:
    pm = db.scalar(select(PersonalModel).where(PersonalModel.user_id == user_id))
    n = db.scalar(select(func.count()).select_from(PersonalExample).where(PersonalExample.user_id == user_id)) or 0
    return {"enabled": enabled(), "consent": bool(pm and pm.consent), "status": pm.status if pm else "collecting", "examples": n}


def set_consent(db: Session, p, consent: bool) -> dict:
    pm = db.scalar(select(PersonalModel).where(PersonalModel.user_id == p.id))
    if pm is None:
        pm = PersonalModel(tenant_id=p.tenant_id, user_id=p.id)
        db.add(pm)
    pm.consent, pm.consented_at = consent, datetime.now(UTC) if consent else None
    if not consent:  # withdrawing deletes everything kept
        db.execute(delete(PersonalExample).where(PersonalExample.user_id == p.id))
        pm.status = "collecting"
    db.flush()
    return state(db, p.id)


def keep(db: Session, p, vid, node: str, question: str, got: dict, note: str) -> None:
    """Keep one model-written, note-grounded answer, only with the switch on and the learner's agreement."""
    if not enabled() or not got.get("ok") or got.get("verbatim"):
        return
    s = state(db, p.id)
    if not s["consent"] or s["examples"] >= KEEP_MAX:
        return
    db.add(PersonalExample(tenant_id=p.tenant_id, user_id=p.id, version_id=vid, node_id=node, question=question[:400], answer=got["answer"],
                           citations=got.get("citations", []), note=note))

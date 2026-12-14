"""Spaced recall (step 24). Deterministic: an unaided correct recall moves one step up the interval ladder, a hinted
correct recall stays, a miss moves two steps down. Due dates fall at the start of the learner's local day, so a review
is never "due" at an odd hour because of UTC. Recalls are formative: they never touch official marks."""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ReviewSchedule, Reminder

INTERVALS = (1, 3, 7, 14, 30, 60, 90)


def intervals(course) -> tuple[int, ...]:
    cfg = ((course.settings or {}).get("retention") or {}).get("intervals") if course else None
    if cfg and all(isinstance(d, int) and d > 0 for d in cfg) and list(cfg) == sorted(cfg):
        return tuple(cfg)
    return INTERVALS


def local_due(now: datetime, days: int, tz: str | None = None) -> datetime:
    z = ZoneInfo(tz or settings.display_tz)
    day = now.astimezone(z).date() + timedelta(days=days)
    return datetime.combine(day, time(0), z).astimezone(UTC)


def next_stage(stage: int, correct: bool, hinted: bool, n: int) -> int:
    if correct and not hinted:
        return min(stage + 1, n - 1)
    if correct:
        return stage
    return max(stage - 2, 0)


def overdue_days(due_at: datetime, now: datetime, tz: str | None = None) -> int:
    """0 when not overdue; at least 1 once the due day has passed. A missed review stays overdue; it is never scored."""
    z = ZoneInfo(tz or settings.display_tz)
    days = (now.astimezone(z).date() - due_at.astimezone(z).date()).days
    return max(days, 1) if days > 0 else 0


def ensure(db: Session, tenant_id, user_id, vid, node: str, now: datetime, ivs) -> ReviewSchedule:
    s = db.scalar(select(ReviewSchedule).where(ReviewSchedule.user_id == user_id, ReviewSchedule.version_id == vid, ReviewSchedule.node_id == node))
    if s is None:
        s = ReviewSchedule(tenant_id=tenant_id, user_id=user_id, version_id=vid, node_id=node, stage=0,
                           due_at=local_due(now, ivs[0]), history=[], created_at=now, updated_at=now)
        db.add(s)
        db.flush()
    return s


def remind(db: Session, now: datetime | None = None) -> int:
    """Create one reminder per due review. Safe to run concurrently or twice: the unique key absorbs duplicates."""
    now = now or datetime.now(UTC)
    rows = [{"tenant_id": s.tenant_id, "schedule_id": s.id, "user_id": s.user_id, "due_at": s.due_at, "created_at": now}
            for s in db.scalars(select(ReviewSchedule).where(ReviewSchedule.due_at <= now))]
    if not rows:
        return 0
    made = db.scalars(insert(Reminder).values(rows).on_conflict_do_nothing(index_elements=["schedule_id", "due_at"]).returning(Reminder.id)).all()
    db.commit()
    return len(made)


try:
    from app.worker import celery

    @celery.task(name="retention.remind")
    def remind_task() -> int:  # schedule daily (or hourly) with celery beat or cron
        from app.db import SessionLocal

        with SessionLocal() as db:
            return remind(db)
except ImportError:  # pragma: no cover
    pass


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["remind"]:
        from app.db import SessionLocal

        print({"reminders": remind(SessionLocal())})
    else:
        n = len(INTERVALS)
        assert next_stage(0, True, False, n) == 1 and next_stage(6, True, False, n) == 6
        assert next_stage(3, True, True, n) == 3 and next_stage(3, False, False, n) == 1 and next_stage(1, False, True, n) == 0
        late = datetime(2026, 1, 10, 20, 0, tzinfo=UTC)  # 01:30 on 11 Jan in Kolkata
        assert local_due(late, 1, "Asia/Kolkata") == datetime(2026, 1, 11, 18, 30, tzinfo=UTC)  # 00:00 on 12 Jan local
        assert overdue_days(local_due(late, 1, "Asia/Kolkata"), late + timedelta(days=1), "Asia/Kolkata") == 0
        assert overdue_days(local_due(late, 1, "Asia/Kolkata"), late + timedelta(days=1, hours=23), "Asia/Kolkata") == 1
        print("retention ok")

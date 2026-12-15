"""Background jobs: rows in `job` are the outbox; the worker executes them idempotently.

enqueue() writes the row inside the caller's transaction; dispatch() hands committed ids to Celery
(inline when CELERY_EAGER=true). A job runs only when every dependency has succeeded.
"""
import logging
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.logging_setup import redact
from app.models import Job
from app.worker import celery

log = logging.getLogger("app.jobs")
HANDLERS: dict[str, Callable[[Session, Job], dict]] = {}


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn

    return deco


def enqueue(db: Session, tenant_id, kind: str, payload: dict, *, key: str | None = None, build_id=None,
            depends_on: list | None = None, fingerprint: str | None = None, user_id=None, max_attempts: int = 3) -> Job:
    if key:
        existing = db.scalar(select(Job).where(Job.idempotency_key == key))
        if existing:
            return existing
    job = Job(tenant_id=tenant_id, kind=kind, payload=payload, idempotency_key=key, build_id=build_id,
              depends_on=[str(d) for d in depends_on or []], fingerprint=fingerprint, created_by=user_id,
              max_attempts=max_attempts)
    db.add(job)
    db.flush()
    return job


_inline = threading.local()


def dispatch(*job_ids, wait: bool = False) -> None:
    """Queue jobs. Without a worker (celery_eager) they run in one background thread, so the request that started them
    returns at once; wait=True (or a job started from that thread) runs them right here."""
    ids = [str(j) for j in job_ids]
    if not ids:
        return
    if not settings.celery_eager:
        for jid in ids:
            run_job.delay(jid)
    elif wait or getattr(_inline, "on", False) or not settings.jobs_in_background:
        _run_here(ids)
    else:  # ponytail: one in-process thread per dispatch for a dev box without a worker; production runs a celery worker
        threading.Thread(target=_run_here, args=(ids,), daemon=True, name="jobs").start()


def _run_here(ids: list[str]) -> None:
    before, _inline.on = getattr(_inline, "on", False), True
    try:
        for jid in ids:
            run_job(jid)
    finally:
        _inline.on = before


@celery.task(name="run_job")
def run_job(job_id: str) -> str:
    with SessionLocal() as db:
        job = db.scalar(select(Job).where(Job.id == uuid.UUID(job_id)).with_for_update(skip_locked=True))
        if job is None or job.status != "queued":
            return "skipped"  # already running/done elsewhere: duplicate delivery is harmless
        if job.build_id:
            from app.models import Build

            b = db.get(Build, job.build_id)
            if b.status == "paused":
                db.commit()
                return "paused"
            if b.status == "cancelled":
                job.status = "cancelled"
                db.commit()
                return "cancelled"
        deps = list(db.scalars(select(Job).where(Job.id.in_([uuid.UUID(d) for d in job.depends_on])))) if job.depends_on else []
        if any(d.status in ("failed", "cancelled") for d in deps):
            job.status = "blocked"
            db.commit()
            return "blocked"
        if any(d.status != "succeeded" for d in deps):
            db.commit()
            return "waiting"
        job.status, job.started_at = "running", datetime.now(UTC)
        job.attempts += 1
        db.commit()
        try:
            result = HANDLERS[job.kind](db, job)
            job.status, job.result, job.error = "succeeded", result or {}, None
        except Exception as e:
            db.rollback()
            job = db.get(Job, uuid.UUID(job_id))
            log.exception("job %s failed", job.kind)
            job.error = redact(str(e))[:500]
            job.status = "failed"
        job.finished_at = datetime.now(UTC)
        if job.build_id:
            from app.models import Build

            b = db.get(Build, job.build_id)
            states = [s for (s,) in db.execute(select(Job.status).where(Job.build_id == job.build_id, Job.id != job.id))] + [job.status]
            if b.status == "running" and all(s in ("succeeded", "failed", "cancelled", "blocked") for s in states):
                b.status = "failed" if any(s in ("failed", "blocked") for s in states) else "done"
        db.commit()
        if job.status == "succeeded":
            waiting = db.scalars(select(Job).where(Job.status == "queued", Job.depends_on.contains([job_id])))
            dispatch(*[w.id for w in waiting])
        return job.status


def retry(db: Session, job: Job) -> Job:
    """Retry a failed job (and unblock dependants). Persisted results are never redone: handlers check first."""
    if job.status not in ("failed", "blocked", "cancelled"):
        return job
    job.status, job.error = "queued", None
    if job.attempts >= job.max_attempts:
        job.max_attempts = job.attempts + 1
    for dep in db.scalars(select(Job).where(Job.status == "blocked", Job.depends_on.contains([str(job.id)]))):
        dep.status = "queued"
    return job


def job_out(j: Job) -> dict:
    return {"id": str(j.id), "kind": j.kind, "status": j.status, "attempts": j.attempts, "result": j.result,
            "error": j.error, "created_at": j.created_at.isoformat() if j.created_at else None,
            "finished_at": j.finished_at.isoformat() if j.finished_at else None, "depends_on": j.depends_on,
            "build_id": str(j.build_id) if j.build_id else None}

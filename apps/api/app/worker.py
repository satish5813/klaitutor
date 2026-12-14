"""Celery worker. One modular worker for every background job kind.

With CELERY_EAGER=true (default for local runs and tests) tasks run inline, so no Redis is needed.
"""
from celery import Celery

from app.config import settings

celery = Celery("tutor", broker=settings.redis_url, backend=None)
celery.conf.update(task_always_eager=settings.celery_eager, task_acks_late=True, worker_prefetch_multiplier=1,
                   timezone="UTC", enable_utc=True, broker_connection_retry_on_startup=True,
                   imports=("app.jobs", "app.routes"))  # app.routes registers every job handler
app = celery

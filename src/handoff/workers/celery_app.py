from __future__ import annotations

from celery import Celery

from handoff.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "handoff",
    broker=settings.redis_url,
    include=["handoff.workers.tasks"],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_ignore_result=True,
)

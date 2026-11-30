from __future__ import annotations

from typing import Any

from celery import Celery
from celery.signals import setup_logging

from handoff.core.config import get_settings
from handoff.core.logging import configure_logging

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


@setup_logging.connect
def _use_json_logging(**_kwargs: Any) -> None:
    configure_logging(settings.log_level)

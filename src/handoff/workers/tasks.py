from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

from celery import Task

from handoff.db.models import JobStatus
from handoff.workers.celery_app import celery_app
from handoff.workers.delivery import deliver_job

RETRY_DELAY_SECONDS = 15


# The attempt budget lives on the job row, so Celery's own retry limit is switched off:
# the task keeps rescheduling only while the row says the job is still queued.
@celery_app.task(name="handoff.deliver_job", bind=True, max_retries=None)
def deliver_job_task(self: Task[Any, Any], job_id: str) -> str:
    status = asyncio.run(deliver_job(UUID(job_id)))
    if status is JobStatus.queued:
        raise self.retry(countdown=RETRY_DELAY_SECONDS * (self.request.retries + 1))
    return job_id

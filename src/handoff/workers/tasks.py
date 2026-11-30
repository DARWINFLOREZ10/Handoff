from __future__ import annotations

import asyncio
from uuid import UUID

from handoff.workers.celery_app import celery_app
from handoff.workers.delivery import deliver_job


@celery_app.task(name="handoff.deliver_job")
def deliver_job_task(job_id: str) -> str:
    asyncio.run(deliver_job(UUID(job_id)))
    return job_id

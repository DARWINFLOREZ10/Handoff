from __future__ import annotations

from handoff.main import app as handoff_app
from handoff.workers.celery_app import celery_app


def test_entrypoints_are_loaded() -> None:
    assert handoff_app.title == "Handoff"
    assert celery_app.main == "handoff"
    assert "handoff.deliver_job" in celery_app.tasks


def test_docs_explain_how_to_try_the_api() -> None:
    description = handoff_app.openapi()["info"]["description"]

    assert "/api/v1/auth/register" in description
    assert "Authorize" in description

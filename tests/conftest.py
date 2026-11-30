from __future__ import annotations

import io
import json
import logging
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://handoff:handoff@127.0.0.1:5432/handoff")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-that-is-long-enough-for-hs256")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("ENVIRONMENT", "test")

import psycopg
import pytest
from fastapi.testclient import TestClient

from handoff.app import create_app
from handoff.core.logging import JsonFormatter

ROOT = Path(__file__).resolve().parents[1]

LogReader = Callable[[], list[dict[str, object]]]


@pytest.fixture(scope="session", autouse=True)
def migrate() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)


def _truncate() -> None:
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "TRUNCATE TABLE audit_logs, jobs, workflow_executions, workflows, "
            "memberships, organizations, users RESTART IDENTITY CASCADE"
        )


@pytest.fixture()
def client():
    _truncate()
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def no_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    from handoff.workers import tasks

    monkeypatch.setattr(tasks.deliver_job_task, "delay", lambda job_id: job_id)


@pytest.fixture()
def read_logs() -> Iterator[LogReader]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("handoff")
    logger.addHandler(handler)
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    logger.removeHandler(handler)

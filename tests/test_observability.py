from __future__ import annotations

import json
import logging
from uuid import uuid4

from conftest import LogReader
from fastapi.testclient import TestClient

from handoff.app import create_app
from handoff.core.logging import JsonFormatter, log_context


def test_http_errors_share_one_shape(client: TestClient) -> None:
    unauthenticated = client.get("/api/v1/organizations")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json() == {
        "error": {"code": "unauthorized", "message": "Not authenticated"}
    }
    assert unauthenticated.headers["WWW-Authenticate"] == "Bearer"

    invalid = client.post("/api/v1/auth/register", json={"email": "nope", "password": "x"})
    assert invalid.status_code == 422
    error = invalid.json()["error"]
    assert error["code"] == "validation_error"
    assert {tuple(field["location"]) for field in error["fields"]} == {
        ("body", "email"),
        ("body", "password"),
    }


def test_unhandled_errors_are_logged_and_hidden(read_logs: LogReader) -> None:
    application = create_app()

    @application.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret detail")

    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get("/boom")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_server_error", "message": "Internal server error."}
    }
    assert "secret detail" not in response.text
    logged = [line for line in read_logs() if line["event"] == "unhandled_error"]
    assert logged[0]["path"] == "/boom"
    assert "secret detail" in str(logged[0]["exc_info"])


def test_request_id_is_echoed_and_logged(client: TestClient, read_logs: LogReader) -> None:
    response = client.get("/api/v1/organizations", headers={"X-Request-ID": "req-123"})
    generated = client.get("/api/v1/organizations")

    assert response.headers["X-Request-ID"] == "req-123"
    assert len(generated.headers["X-Request-ID"]) == 32
    completed = [line for line in read_logs() if line["event"] == "request_completed"]
    assert completed[0]["request_id"] == "req-123"
    assert completed[0]["status"] == 401
    assert completed[0]["path"] == "/api/v1/organizations"


def test_probes_log_below_info_and_uvicorn_access_is_silent(
    client: TestClient, read_logs: LogReader
) -> None:
    client.get("/health/live")

    assert [line for line in read_logs() if line["event"] == "request_completed"] == []
    assert logging.getLogger("uvicorn.access").propagate is False


def test_formatter_merges_context_and_extra() -> None:
    record = logging.makeLogRecord({"msg": "delivery_retrying", "levelname": "WARNING"})
    record.attempts = 2
    job_id = str(uuid4())
    with log_context(job_id=job_id, run_id="run"):
        line = json.loads(JsonFormatter().format(record))

    assert line["event"] == "delivery_retrying"
    assert line["job_id"] == job_id
    assert line["run_id"] == "run"
    assert line["attempts"] == 2

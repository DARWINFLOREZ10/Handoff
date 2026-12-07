# Handoff

[![ci](https://github.com/DARWINFLOREZ10/Handoff/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/DARWINFLOREZ10/Handoff/actions/workflows/ci.yml)

A multi-tenant API that runs a workflow step in a background worker instead of inside the HTTP request. I commit the run and its job together. A worker performs one HTTP step, with a retry budget and an idempotency key. Tenant routes require a membership row.

**Stack:** Python 3.12, FastAPI, SQLAlchemy 2 (async), PostgreSQL 16, Alembic, Celery, Redis, JWT auth, Docker, Render. CI runs Ruff, `mypy --strict`, migrations up and down, and pytest with an 80% coverage floor.

**Live:** [handoff-api-e29h.onrender.com](https://handoff-api-e29h.onrender.com/docs). Register there, then use **Authorize** with the same email and password; the page lists the steps. It runs on free plans, so the first request after a quiet spell takes about a minute.

**Status:** I built this as a portfolio system. One step type, one worker process, no production customers.

## Problem

Work done inside the handler dies with the connection. A header that names an organization, without checking membership, is not tenancy.

## Design

```mermaid
flowchart LR
  Client[Client] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  API -->|after commit| Queue[Redis broker]
  Queue --> Worker[Celery worker]
  Worker --> DB
  Worker -->|Idempotency-Key| Target[HTTP step]
  Worker -->|attempt failed, budget left| Queue
```

- **Membership.** `X-Tenant-ID` must match a membership for the caller. No row is 403. An unknown organization is 404.
- **One commit.** The run, the job, and the `run_queued` audit row commit together. The API enqueues only after that commit. If the broker is down, the job stays `queued`.
- **One step.** The worker POSTs the workflow URL with the run payload and `Idempotency-Key: <job id>`. A failed attempt returns the job to `queued` and the task schedules the next one 15 s, then 30 s, later. After three attempts the job is `failed`. A finished job is not sent again.

Register and login issue a JWT. `/auth/token` takes the same credentials as a form, which is what the **Authorize** button in `/docs` sends. Registration also creates a personal organization the user owns. `POST /api/v1/workflows` stores `target_url`. `POST /api/v1/workflows/{id}/runs` starts a run. `GET /api/v1/workflows/{id}/runs/{run_id}` returns status, attempts, and audit actions.

Every error has the same body, `{"error": {"code": "forbidden", "message": "Membership is required."}}`; a 422 adds `fields`. Logs are one JSON object per line. API lines carry `request_id`, which is also returned as `X-Request-ID`. Worker lines carry `job_id` and `run_id`.

`GET /health/live` answers without touching anything. `GET /health/ready` checks PostgreSQL and Redis and answers 503 if either is down.

## Run

Python 3.12, PostgreSQL, and Redis. With Docker:

```bash
docker compose up --build
```

That loads `docker-compose.override.yml`: source mounted, Uvicorn reloading, Postgres and Redis published on the host. To run the image exactly as it is deployed, skip the override:

```bash
docker compose -f docker-compose.yml up --build
```

The API container applies migrations before it starts. The worker starts once the API is healthy and runs `celery -A handoff.workers.celery_app.celery_app worker --concurrency=1`. Compose reads `.env` if it exists; `.env.example` lists every variable.

Without Docker, against the Postgres and Redis published by the override:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
sed -i 's/@postgres:/@127.0.0.1:/; s#redis://redis#redis://127.0.0.1#' .env
alembic upgrade head
uvicorn handoff.main:app --reload
```

API docs: `http://127.0.0.1:8000/docs`.

### A run, end to end

```bash
API=http://127.0.0.1:8000/api/v1

curl -s -X POST $API/auth/register -H 'Content-Type: application/json' \
  -d '{"email": "ada@example.com", "password": "correct-horse-battery", "full_name": "Ada"}'

TOKEN=$(curl -s -X POST $API/auth/login -H 'Content-Type: application/json' \
  -d '{"email": "ada@example.com", "password": "correct-horse-battery"}' | jq -r .access_token)

TENANT=$(curl -s $API/organizations -H "Authorization: Bearer $TOKEN" | jq -r '.[0].id')

WORKFLOW=$(curl -s -X POST $API/workflows \
  -H "Authorization: Bearer $TOKEN" -H "X-Tenant-ID: $TENANT" -H 'Content-Type: application/json' \
  -d '{"name": "Notify", "target_url": "https://httpbin.org/post"}' | jq -r .id)

RUN=$(curl -s -X POST $API/workflows/$WORKFLOW/runs \
  -H "Authorization: Bearer $TOKEN" -H "X-Tenant-ID: $TENANT" -H 'Content-Type: application/json' \
  -d '{"input_payload": {"order": 42}}' | jq -r .id)

curl -s $API/workflows/$WORKFLOW/runs/$RUN -H "Authorization: Bearer $TOKEN" -H "X-Tenant-ID: $TENANT"
```

Right after the start the run is `queued` with `attempts: 0`. Once the worker has delivered it:

```json
{"status": "succeeded", "job_status": "succeeded", "attempts": 1, "audit": ["run_queued", "job_succeeded"]}
```

A receiver that fails the first call shows `"attempts": 2` and `["run_queued", "job_retrying", "job_succeeded"]`, with the same `Idempotency-Key` on both calls.

## Tests

`pytest` applies the Alembic migration to PostgreSQL and covers membership (403 and 404), the single commit that stores the run and the job, retry and rescheduling, the attempt budget, a success that is not delivered twice, the error body, the log fields, both health probes, the database URL normalization, and the production secret check. Readiness tests need Redis; enqueue itself is isolated from the broker.

CI runs Ruff (lint and format), `mypy --strict`, a migration upgrade, downgrade, and upgrade, the suite with an 80% coverage floor, and a Docker build, against Postgres and Redis service containers.

## Deploy

`render.yaml` is a Render Blueprint, entirely on free plans: one Docker web service, a Render Postgres database, and a Render Key Value instance as the broker. Render has no free background worker, so the web service starts the image with `entrypoint.sh all`, which applies migrations and then runs Uvicorn and the Celery worker side by side. If either process exits, the container exits and Render restarts it. All three resources sit in one region and talk over the private network.

1. In the Render dashboard choose **New > Blueprint** and connect this repository.
2. Render reads `render.yaml` and lists `handoff-api`, `handoff-queue`, and `handoff-db`. Apply it.
3. Render creates the database and the Key Value instance and generates `JWT_SECRET_KEY`.
4. Each deploy runs `alembic upgrade head` before Uvicorn starts. Render routes traffic only after `/health/ready` answers 200.
5. Pushes to `main` redeploy the service.

| Variable | Source | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `production` | Turns on the secret check. |
| `JWT_SECRET_KEY` | generated by Render | Signs tokens. Production refuses the development value or fewer than 32 characters. |
| `DATABASE_URL` | `fromDatabase: handoff-db` | Render gives `postgresql://`; settings rewrite it to `postgresql+asyncpg://`. |
| `REDIS_URL` | `fromService: handoff-queue` | Celery broker and readiness check. |
| `PORT` | set by Render | Uvicorn listens on it, `8000` otherwise. |
| `LOG_LEVEL` | default `INFO` | Root log level. |
| `CORS_ORIGINS` | default `http://localhost:3000` | Comma-separated origins. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS` | default `15` and `7` | Token lifetimes. |

The free plans have costs of their own. The service sleeps after a stretch without traffic, and the worker sleeps with it, so a retry that comes due while it sleeps waits for the next request; the first request after a sleep takes noticeably longer. Free Postgres expires after 30 days. Free Key Value keeps nothing across a restart, and a job whose message is lost that way stays `queued` in Postgres. Moving to paid plans needs no code change: the worker becomes its own service running `entrypoint.sh worker`, and the web service goes back to the default `api` command.

## Limits

One HTTP step. One worker process should run at a time: the row lock is held during the POST, so the entrypoint pins Celery to one process and the Blueprint runs one instance. Each database session opens its own connection. There is no lease, no scheduler, no second step type, and no Google OAuth, reports, or API keys. A crashed worker can leave a call in flight and send it again; the receiver dedupes on the job id. A job whose message is lost from the broker stays `queued` until something enqueues it again; nothing sweeps for those. Migrations run on API start, which is safe for one API instance and not for several starting at once. This is not a multi-region workflow engine.

## Decisions

- [ADR 001 Async boundary](docs/adr-001-async-boundary.md)
- [ADR 002 Token and password libraries](docs/adr-002-token-and-password-libraries.md)
- [ADR 003 Migrations on start](docs/adr-003-migrations-on-start.md)
- [ADR 004 Worker inside the web service](docs/adr-004-worker-inside-the-web-service.md)

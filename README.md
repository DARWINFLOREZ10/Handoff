# Handoff

[![ci](https://github.com/DARWINFLOREZ10/Handoff/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/DARWINFLOREZ10/Handoff/actions/workflows/ci.yml)

A workflow run that leaves the request. I commit the run and its job together. A worker performs one HTTP step, with a retry budget and an idempotency key. Tenant routes require a membership row.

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

Register and login issue a JWT. Registration also creates a personal organization the user owns. `POST /api/v1/workflows` stores `target_url`. `POST /api/v1/workflows/{id}/runs` starts a run. `GET /api/v1/workflows/{id}/runs/{run_id}` returns status, attempts, and audit actions.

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

`render.yaml` is a Render Blueprint: the API as a Docker web service, the worker as a Docker background worker, a Render Postgres database, and a Render Key Value instance as the broker. All four sit in one region and talk over the private network.

1. In the Render dashboard choose **New > Blueprint** and connect this repository.
2. Render reads `render.yaml` and lists `handoff-api`, `handoff-worker`, `handoff-queue`, and `handoff-db`. Apply it.
3. Render creates the database and Key Value instance, generates `JWT_SECRET_KEY` on the API, and copies it to the worker.
4. Each API deploy runs `alembic upgrade head` before Uvicorn starts. Render routes traffic only after `/health/ready` answers 200.
5. Pushes to `master` redeploy both services.

| Variable | Service | Source | Purpose |
| --- | --- | --- | --- |
| `ENVIRONMENT` | API, worker | `production` | Turns on the secret check. |
| `JWT_SECRET_KEY` | API, worker | generated on the API, copied to the worker | Signs tokens. Production refuses the development value or fewer than 32 characters. |
| `DATABASE_URL` | API, worker | `fromDatabase: handoff-db` | Render gives `postgresql://`; settings rewrite it to `postgresql+asyncpg://`. |
| `REDIS_URL` | API, worker | `fromService: handoff-queue` | Celery broker and readiness check. |
| `PORT` | API | set by Render | Uvicorn listens on it, `8000` otherwise. |
| `LOG_LEVEL` | API, worker | default `INFO` | Root log level. |
| `CORS_ORIGINS` | API | default `http://localhost:3000` | Comma-separated origins. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS` | API | default `15` and `7` | Token lifetimes. |

Render has no free plan for background workers, so the worker is on Starter. The web service, Postgres, and Key Value are on free plans: the API sleeps after idle time, free Postgres expires after 30 days, and free Key Value keeps nothing across a restart. A queued job that is lost that way stays `queued` in Postgres.

## Limits

One HTTP step. One worker process should run at a time: the row lock is held during the POST, so the Blueprint and the entrypoint both pin it to one. Each database session opens its own connection. There is no lease, no scheduler, no second step type, and no Google OAuth, reports, or API keys. A crashed worker can leave a call in flight and send it again; the receiver dedupes on the job id. A job whose message is lost from the broker stays `queued` until something enqueues it again; nothing sweeps for those. Migrations run on API start, which is safe for one API instance and not for several starting at once. This is not a multi-region workflow engine.

## Decisions

- [ADR 001 Async boundary](docs/adr-001-async-boundary.md)
- [ADR 002 Token and password libraries](docs/adr-002-token-and-password-libraries.md)
- [ADR 003 Migrations on start](docs/adr-003-migrations-on-start.md)

# ADR 003 Migrations on start

## Context

The schema has to match the code that is about to serve traffic. On Render a pre-deploy command exists only on paid web services, and I do not want a deploy to depend on someone remembering to run `alembic upgrade head` by hand.

## Decision

The image entrypoint runs `alembic upgrade head` and only then `exec`s Uvicorn. Render's health check points at `/health/ready`, so a deploy whose migration fails never becomes healthy and the previous instance keeps serving. The worker does not migrate; in Compose it waits until the API is healthy, which means the schema is already in place.

Alembic reads the database URL from the same settings as the application. Render's `postgresql://` URL is normalized there once, and Alembic derives its synchronous `psycopg` URL from that.

The initial migration drops its enum types on downgrade, so CI can upgrade, downgrade, and upgrade again on every push.

## Consequences

This is safe for one API instance. Two instances starting at once would race on the same migration; if I scale the API out I will move migrations to a pre-deploy step or take a Postgres advisory lock around them. Every migration has to be compatible with the code that is still running until the new instance passes its health check, because the old one keeps serving against the migrated schema in the meantime. A long migration delays startup and can exceed the platform's start timeout.

# ADR 004 Worker inside the web service

## Context

I deploy Handoff on Render's free plans. Free web services, Postgres, and Key Value exist; free background workers do not. Without a worker, every run stays `queued` forever, which defeats the point of the system.

## Decision

The image entrypoint has an `all` mode. It applies migrations, then starts the Celery worker and Uvicorn as two background processes of one Bash script, and waits for the first of them to exit. When one exits, the script stops the other and exits with that status, so Render restarts the whole container instead of leaving half of it running. A `SIGTERM` from a redeploy is passed to both, and Celery finishes its current task before it stops.

The `api` and `worker` modes stay as they were. Compose keeps them as two services, and a paid Render setup would too.

## Consequences

The worker shares 512 MB and one shared CPU with the API, and it sleeps when Render puts the idle web service to sleep. A retry that comes due while the service sleeps runs after the next request wakes it. Logs from both processes arrive in one stream, told apart by the `logger` field. There is no supervisor beyond the script: a process that hangs without exiting is caught only by the readiness probe, and only on the API side. I accept these limits for a free portfolio deployment. Splitting the worker out again is a change to `render.yaml`, not to the code.

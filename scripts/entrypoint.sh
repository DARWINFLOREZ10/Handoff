#!/usr/bin/env bash
set -euo pipefail

run_api() {
  exec uvicorn handoff.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-access-log
}

run_worker() {
  # One process: the job row lock is held across the HTTP call (see "Limits" in the README).
  exec celery -A handoff.workers.celery_app.celery_app worker \
    --concurrency=1 --loglevel="${LOG_LEVEL:-INFO}" --without-mingle --without-gossip
}

case "${1:-api}" in
  api)
    # The API owns the schema: it migrates before it accepts traffic, so every deploy
    # either starts on the current schema or fails before the old instance is replaced.
    alembic upgrade head
    run_api
    ;;
  worker)
    run_worker
    ;;
  all)
    # Render has no free background worker, so on the free plan both run in the web
    # container. If either one exits, the container exits and the platform restarts it.
    alembic upgrade head
    run_worker &
    run_api &
    trap 'kill -TERM $(jobs -p) 2>/dev/null || true' TERM INT
    set +e
    wait -n
    status=$?
    kill -TERM $(jobs -p) 2>/dev/null
    wait
    exit "$status"
    ;;
  *)
    exec "$@"
    ;;
esac

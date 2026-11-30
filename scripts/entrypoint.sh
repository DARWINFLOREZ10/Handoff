#!/bin/sh
set -eu

case "${1:-api}" in
  api)
    # The API owns the schema: it migrates before it accepts traffic, so every deploy
    # either starts on the current schema or fails before the old instance is replaced.
    alembic upgrade head
    exec uvicorn handoff.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-access-log
    ;;
  worker)
    # One process: the job row lock is held across the HTTP call, so a second consumer
    # would only wait on it. See "Limits" in the README.
    exec celery -A handoff.workers.celery_app.celery_app worker \
      --concurrency=1 --loglevel="${LOG_LEVEL:-INFO}" --without-mingle --without-gossip
    ;;
  *)
    exec "$@"
    ;;
esac

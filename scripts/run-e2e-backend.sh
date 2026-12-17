#!/usr/bin/env bash
set -euo pipefail

# Safety checks: refuse to run against dev DB or dev storage.
: "${DATABASE_URL:?DATABASE_URL is required}"
: "${STORAGE_DIR:?STORAGE_DIR is required}"
: "${FRONTEND_ORIGIN:?FRONTEND_ORIGIN is required}"
: "${JWT_SECRET_KEY:?JWT_SECRET_KEY is required}"

if [[ "$DATABASE_URL" == *"dmc_ticket_db"* && "$DATABASE_URL" != *"dmc_ticket_db_e2e"* ]]; then
  echo "Refusing: DATABASE_URL points to development database." >&2
  exit 1
fi
if [[ "$DATABASE_URL" != *"dmc_ticket_db_e2e"* ]]; then
  echo "Refusing: DATABASE_URL must point to dmc_ticket_db_e2e." >&2
  exit 1
fi
if [[ "$STORAGE_DIR" == *"/storage/uploads"* && "$STORAGE_DIR" != *"e2e"* ]]; then
  echo "Refusing: STORAGE_DIR points to development uploads." >&2
  exit 1
fi
if [[ "$STORAGE_DIR" != *"e2e"* ]]; then
  echo "Refusing: STORAGE_DIR must be an explicit e2e path." >&2
  exit 1
fi

export ENVIRONMENT="${ENVIRONMENT:-test}"
exec "$(dirname "$0")/../backend/.venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port "${E2E_BACKEND_PORT:-8012}"

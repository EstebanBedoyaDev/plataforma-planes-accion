#!/usr/bin/env bash
# API de las pruebas e2e (la lanza Playwright, ver playwright.config.ts): migra la BD planes_e2e (vacía), siembra
# los datos ficticios y sirve en 127.0.0.1:8100. Las variables (BD, secretos, SMTP) las pone e2e/env.ts.
set -euo pipefail
cd "$(dirname "$0")/../../apps/api"
PY="${PYTHON:-python}"
mkdir -p "$STORAGE_DIR"
"$PY" -m alembic upgrade head
"$PY" -m app.cli.seed
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8100

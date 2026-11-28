#!/usr/bin/env bash
# make e2e [ARGS="..."]: entorno e2e limpio (MySQL planes_e2e en memoria + Mailpit propio), la suite de Playwright
# y limpieza al terminar. Nunca toca la BD ni la bandeja de desarrollo. Los argumentos van a `playwright test`.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
PY="${PYTHON:-python}"
COMPOSE=(docker compose -f ../infra/docker-compose.e2e.yml)

# Secretos de un solo uso, generados al vuelo si no vienen del entorno (CI los genera y enmascara antes).
if [ -z "${SECRET_KEY:-}" ]; then SECRET_KEY="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(48))')"; fi
if [ -z "${SEED_PASSWORD:-}" ]; then SEED_PASSWORD="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(18))')"; fi
export SECRET_KEY SEED_PASSWORD PYTHON="$PY"

cleanup() { [ -n "${E2E_KEEP:-}" ] || "${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1; }
trap cleanup EXIT

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1
rm -rf .tmp capturas
mkdir -p .tmp
"${COMPOSE[@]}" up -d --wait || exit 1
npx playwright test "$@"

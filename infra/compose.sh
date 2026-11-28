#!/usr/bin/env bash
# docker compose de producción con el .env y la etiqueta desplegada: infra/compose.sh ps | logs api | exec api …
set -euo pipefail
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"
check_env
compose "$@"

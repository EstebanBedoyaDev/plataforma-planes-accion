#!/usr/bin/env bash
# Vuelve a las imágenes del despliegue anterior (siguen en disco: no reconstruye) y corre el humo.
# Si el despliegue que se deshace traía migraciones, ver docs/despliegue.md «Rollback» antes de usarlo.
set -euo pipefail
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"
check_env
prev="$(cat "$STATE_DIR/previo" 2>/dev/null || true)"
cur="$(current_tag)"
[ -n "$prev" ] || die "no hay despliegue previo registrado en $STATE_DIR/previo"
docker image inspect "planes-api:$prev" "planes-web:$prev" >/dev/null || die "faltan las imágenes de $prev"

log "Rollback: $cur → $prev"
IMAGE_TAG="$prev" compose up -d --wait --no-build
echo "$prev" >"$STATE_DIR/desplegado"
echo "$cur" >"$STATE_DIR/previo"
run_smoke
log "En marcha: $prev. El repo sigue en el commit nuevo: corrige y vuelve a desplegar (infra/deploy.sh)."

#!/usr/bin/env bash
# Actualiza producción a lo último de la rama: git pull → build → respaldo → migraciones → up → humo.
# Imágenes etiquetadas con el commit: la anterior queda en disco para infra/rollback.sh. Nunca corre el seed.
set -euo pipefail
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"
check_env
mkdir -p "$STATE_DIR"

cd "$REPO_DIR"
git pull --ff-only
new="$(git rev-parse --short HEAD)"
prev="$(current_tag)"
log "Desplegando $new (en marcha: ${prev:-ninguna})"

IMAGE_TAG="$new" compose build --pull

if [ -n "$prev" ]; then
	log "Respaldo previo al despliegue"
	"$INFRA_DIR/backup.sh" "antes-de-$new"
fi

IMAGE_TAG="$new" compose up -d --wait mysql
log "Migraciones (alembic upgrade head)"
IMAGE_TAG="$new" compose run --rm --no-deps api alembic upgrade head
IMAGE_TAG="$new" compose up -d --wait --remove-orphans

[ -n "$prev" ] && [ "$prev" != "$new" ] && echo "$prev" >"$STATE_DIR/previo"
echo "$new" >"$STATE_DIR/desplegado"
log "En marcha: $new"

run_smoke
log "Despliegue de $new terminado. Si algo falla: infra/rollback.sh (docs/despliegue.md, «Rollback»)."

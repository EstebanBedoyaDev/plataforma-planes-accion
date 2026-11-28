# shellcheck shell=bash disable=SC2034  # variables que usan los scripts que cargan este archivo
# Funciones comunes de los scripts de producción (se carga con `source`; no se ejecuta solo).
# Nunca imprime secretos: de infra/.env.prod solo se leen valores no secretos (DOMAIN).

INFRA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$INFRA_DIR")"
ENV_FILE="$INFRA_DIR/.env.prod"
COMPOSE_FILE="$INFRA_DIR/docker-compose.prod.yml"
STATE_DIR="${PLANES_STATE_DIR:-/var/lib/planes}" # etiquetas desplegada y previa (para el rollback)
BACKUP_ROOT="${PLANES_BACKUP_DIR:-/var/backups/planes}"
SMOKE_IMAGE="mcr.microsoft.com/playwright:v1.65.1-noble" # misma versión que e2e/package.json

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
die() {
	log "ERROR: $*" >&2
	exit 1
}

check_env() {
	[ -f "$ENV_FILE" ] || die "falta $ENV_FILE (ver docs/despliegue.md, paso «Archivo .env»)"
	[ "$(stat -c %a "$ENV_FILE")" = "600" ] || die "$ENV_FILE debe tener permisos 600: chmod 600 $ENV_FILE"
}

# Valor de una variable NO secreta del .env (p. ej. DOMAIN), sin comillas
env_get() {
	grep -E "^$1=" "$ENV_FILE" | head -n1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//'
}

# Etiqueta de las imágenes en marcha (si no viene IMAGE_TAG): la que dejó el último despliegue
current_tag() { cat "$STATE_DIR/desplegado" 2>/dev/null || true; }

compose() {
	IMAGE_TAG="${IMAGE_TAG:-$(current_tag)}" docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"
}

# Prueba de humo (e2e/smoke) en el contenedor oficial de Playwright: no hace falta Node en el servidor. El dominio
# apunta a esta máquina (host-gateway): no depende del NAT de Oracle. Desde el PC, `make smoke` es la prueba externa.
run_smoke() {
	local domain
	domain="$(env_get DOMAIN)"
	[ -n "$domain" ] || die "falta DOMAIN en $ENV_FILE"
	log "Prueba de humo contra https://$domain"
	docker run --rm --add-host "$domain:host-gateway" -e SMOKE_URL="https://$domain" -e CI=1 \
		-v "$REPO_DIR/e2e:/src:ro" "$SMOKE_IMAGE" \
		sh -c 'cp -r /src /tmp/e2e && cd /tmp/e2e && rm -rf node_modules && npm ci --no-audit --no-fund --loglevel=error && npx playwright test -c playwright.smoke.config.ts'
}

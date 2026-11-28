# shellcheck shell=bash disable=SC2034  # variables que usan los scripts que cargan este archivo
# Funciones comunes de los scripts de producción (se carga con `source`; no se ejecuta solo).
# Nunca imprime secretos. env_get puede leer uno hacia una variable (gen-secrets.sh arma DATABASE_URL), nunca a la
# terminal ni a un log.
#
# OJO con `set -euo pipefail` (lo usan todos los scripts): un pipeline que falla dentro de un `$(…)` asignado termina
# el script EN SILENCIO, sin mensaje. Un `grep` sin coincidencias sale con 1, `find` sobre una carpeta que no existe
# también y `head` corta la tubería (SIGPIPE): en pipelines, `{ grep … || true; }`. Al revés, un `$(…)` usado como
# argumento NO detiene el script si falla: asignarlo antes (`v="$(…)"; f "$v"`). Y dentro de una función llamada en
# un `$(…)` no rige `-e`: la función devuelve su código explícitamente. Pruebas: apps/api/tests/test_infra_scripts.py.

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

# Valor de una variable del .env, sin comillas dobles. Vacío si no está: quien llama lo comprueba con `die`
env_get() {
	{ grep -E "^$1=" "$ENV_FILE" || true; } | sed -n -e '1{s/^[^=]*=//' -e 's/^"//' -e 's/"$//' -e p -e '}'
}

# Aleatorio alfanumérico de $1 caracteres (sin caracteres que haya que escapar en una URL). Sin `head`: no hay SIGPIPE
random_alnum() {
	local s
	s="$(openssl rand -base64 192 | tr -dc 'A-Za-z0-9')"
	[ "${#s}" -ge "$1" ] || die "no se pudo generar un valor aleatorio"
	printf '%s' "${s:0:$1}"
}

# Carpeta del respaldo más reciente de $BACKUP_ROOT (vacío si no hay ninguno o la carpeta no existe)
latest_backup() {
	[ -d "$BACKUP_ROOT" ] || return 0
	find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d | sort | tail -n1
}

# Coherencia BD ↔ archivos de un respaldo. $1: claves (storage_key) referenciadas por la BD, una por línea;
# $2: storage.tar.gz. Imprime los conteos y decide con su código: 0 = coherente (los archivos sin fila solo se
# informan), 1 = falta algún archivo referenciado, 2 = no se pudo leer (tar ausente o dañado). Con el almacenamiento
# vacío (el tar solo trae "./") el grep no encuentra líneas: de ahí el `|| true`.
storage_check() {
	local keys listing files missing orphans
	keys="$(mktemp)"
	listing="$(mktemp)"
	files="$(mktemp)"
	if ! sort -u "$1" >"$keys" || ! tar -tzf "$2" >"$listing" 2>/dev/null; then
		rm -f "$keys" "$listing" "$files"
		return 2
	fi
	{ grep -vE '/$' "$listing" || true; } | sed 's#^\./##' | sort -u >"$files"
	missing="$(comm -23 "$keys" "$files" | wc -l)"
	orphans="$(comm -13 "$keys" "$files" | wc -l)"
	printf 'referenciados=%s en_respaldo=%s sin_archivo=%s sin_fila=%s\n' \
		"$(wc -l <"$keys")" "$(wc -l <"$files")" "$missing" "$orphans"
	rm -f "$keys" "$listing" "$files"
	[ "$missing" -eq 0 ] || return 1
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

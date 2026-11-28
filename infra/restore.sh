#!/usr/bin/env bash
# Restauración de un respaldo de infra/backup.sh.
#   infra/restore.sh --prueba [carpeta]   prueba en una BD temporal (planes_restore_test): no toca producción
#   infra/restore.sh --real <carpeta>     restaura de verdad (BD y archivos): pide confirmación escrita
# Sin carpeta, --prueba usa el respaldo más reciente de /var/backups/planes.
set -euo pipefail
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"
check_env

mode="${1:-}"
dir="${2:-}"
[ "$mode" = "--prueba" ] || [ "$mode" = "--real" ] || die "uso: $0 --prueba [carpeta] | --real <carpeta>"
if [ -z "$dir" ]; then
	[ "$mode" = "--prueba" ] || die "--real exige la carpeta del respaldo"
	dir="$(find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d | sort | tail -n1)"
fi
[ -d "$dir" ] || die "no existe el respaldo $dir"
(cd "$dir" && sha256sum --quiet -c SHA256SUMS) || die "el respaldo $dir está dañado (SHA256SUMS no coincide)"
log "Respaldo: $dir (sumas de verificación OK)"

# SQL como root dentro del contenedor (contraseña de su propio entorno). $1: BD ("" = ninguna); stdin: SQL
mysql_root() {
	# shellcheck disable=SC2016  # se expande dentro del contenedor
	compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot --batch --skip-column-names "$@"' sh "$@"
}

count() { echo "SELECT COUNT(*) FROM $2;" | mysql_root "$1"; }
live_db="$(env_get MYSQL_DATABASE)"
TABLES="users plans actions evidences import_batches audit_log"

if [ "$mode" = "--prueba" ]; then
	test_db="planes_restore_test"
	echo "DROP DATABASE IF EXISTS $test_db; CREATE DATABASE $test_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;" | mysql_root
	trap 'echo "DROP DATABASE IF EXISTS $test_db;" | mysql_root >/dev/null 2>&1 || true' EXIT
	log "Importando el volcado en $test_db"
	gunzip -c "$dir/db.sql.gz" | mysql_root "$test_db"

	printf '%-16s %12s %12s\n' tabla respaldo "en marcha"
	for t in $TABLES; do
		printf '%-16s %12s %12s\n' "$t" "$(count "$test_db" "$t")" "$(count "$live_db" "$t")"
	done
	[ "$(count "$test_db" users)" -gt 0 ] || die "el respaldo no tiene usuarios"

	# Cada archivo referenciado por la BD restaurada debe estar en el tar. Los archivos sin fila (subidos mientras se
	# tomaba el respaldo, o restos de un borrado fallido) solo se informan.
	keys="$(mktemp)"
	files="$(mktemp)"
	echo "SELECT storage_key FROM evidences UNION ALL SELECT storage_key FROM import_batches WHERE storage_key IS NOT NULL;" |
		mysql_root "$test_db" | sort -u >"$keys"
	tar -tzf "$dir/storage.tar.gz" | grep -vE '/$' | sed 's#^\./##' | sort -u >"$files"
	missing="$(comm -23 "$keys" "$files" | wc -l)"
	orphans="$(comm -13 "$keys" "$files" | wc -l)"
	log "Archivos referenciados: $(wc -l <"$keys"); en el respaldo: $(wc -l <"$files"); sin archivo: $missing; sin fila: $orphans"
	rm -f "$keys" "$files"
	[ "$missing" -eq 0 ] || die "faltan $missing archivo(s) referenciados por la BD en el respaldo"
	log "Prueba de restauración OK (la BD temporal $test_db se borra al salir)"
	exit 0
fi

# --real
echo "Esto REEMPLAZA la BD $live_db y todos los archivos subidos por el respaldo $dir."
read -r -p "Escribe RESTAURAR para continuar: " answer
[ "$answer" = "RESTAURAR" ] || die "cancelado"
log "Respaldo de seguridad del estado actual antes de restaurar"
"$INFRA_DIR/backup.sh" "antes-de-restaurar"
compose stop caddy api
echo "DROP DATABASE IF EXISTS $live_db; CREATE DATABASE $live_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;" | mysql_root
gunzip -c "$dir/db.sql.gz" | mysql_root "$live_db"
log "BD restaurada; reponiendo archivos"
compose run --rm --no-deps -T api sh -c 'find /data/storage -mindepth 1 -delete && tar -C /data/storage -xzf -' <"$dir/storage.tar.gz"
# El volcado puede ser de un esquema anterior (p. ej. el respaldo "antes-de-<commit>" de deploy.sh): se lleva al de la
# imagen en marcha. Si es MÁS nuevo que la imagen (restaurar tras un rollback), Alembic no conoce su revisión y se
# detiene aquí, con la API y Caddy parados.
log "Migraciones (alembic upgrade head) sobre la BD restaurada"
compose run --rm --no-deps -T api alembic upgrade head ||
	die "la BD restaurada es de una versión más nueva que la imagen en marcha: despliega esa versión y repite (la API y Caddy siguen parados)"
compose up -d --wait
run_smoke
log "Restauración terminada desde $dir"

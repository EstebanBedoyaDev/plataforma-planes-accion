#!/usr/bin/env bash
# Respaldo: volcado de MySQL (--single-transaction) y tar del almacenamiento de archivos, comprimidos, en
# /var/backups/planes/<fecha UTC>[_etiqueta]/ con permisos 600 (carpetas 700). Retención: 14 días.
# Cron diario (infra/cron.d/planes) y antes de cada despliegue. Los respaldos quedan en la MISMA VM: la copia semanal
# al PC es obligatoria (docs/despliegue.md, «Respaldos»).
set -euo pipefail
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"
check_env
umask 077

dir="$BACKUP_ROOT/$(date -u +%Y-%m-%d_%H%M%SZ)${1:+_$1}"
mkdir -p "$dir"
chmod 700 "$BACKUP_ROOT" "$dir"

# Primero los archivos y después la BD. Los archivos casi nunca se borran (solo al retirar una evidencia pendiente),
# así que toda fila del volcado tiene su archivo en el tar; lo subido entre los dos pasos queda como archivo sin
# fila (inofensivo). En el orden inverso, una evidencia subida entre medias quedaría con fila y sin archivo.
log "Archivos (evidencias y originales del importador)"
compose exec -T api tar -C /data/storage --exclude=./.tmp -cf - . | gzip -6 >"$dir/storage.tar.gz"

# La contraseña se toma del entorno del contenedor de MySQL (MYSQL_PWD): nunca pasa por la línea de comando del host
log "Volcado de la BD"
# shellcheck disable=SC2016  # comillas simples a propósito: se expande dentro del contenedor, no en el host
compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot --single-transaction \
	--routines --triggers --events --set-gtid-purged=OFF --no-tablespaces "$MYSQL_DATABASE"' |
	gzip -6 >"$dir/db.sql.gz"

(cd "$dir" && sha256sum db.sql.gz storage.tar.gz >SHA256SUMS)
chmod 600 "$dir"/*
log "Respaldo listo: $dir ($(du -sh "$dir" | cut -f1))"

# Retención: 14 días
find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -mtime +13 -exec rm -rf {} +

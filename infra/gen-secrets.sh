#!/usr/bin/env bash
# Rellena en infra/.env.prod los secretos que estén vacíos (SECRET_KEY, contraseñas de MySQL y DATABASE_URL) con
# valores aleatorios. No muestra ningún secreto y nunca sobrescribe uno que ya tenga valor.
# La contraseña de Gmail (SMTP_PASSWORD) NO se genera: se pega con un editor (nano infra/.env.prod).
set -euo pipefail
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"
umask 077
[ -f "$ENV_FILE" ] || die "falta $ENV_FILE: cp $INFRA_DIR/.env.prod.example $ENV_FILE"
chmod 600 "$ENV_FILE"

# Aleatorio alfanumérico (sin caracteres que haya que escapar en una URL)
rand() { openssl rand -base64 96 | tr -dc 'A-Za-z0-9' | head -c "$1"; }

# Escribe KEY=valor solo si la línea existe vacía. El valor viaja por el entorno de awk, no por sus argumentos.
set_if_empty() {
	local key="$1" value="$2" tmp
	if grep -qE "^$key=$" "$ENV_FILE"; then
		tmp="$(mktemp "$INFRA_DIR/.env.prod.XXXXXX")"
		K="$key" V="$value" awk 'BEGIN { k = ENVIRON["K"]; v = ENVIRON["V"] }
			$0 == k "=" { print k "=" v; next } { print }' "$ENV_FILE" >"$tmp"
		mv "$tmp" "$ENV_FILE"
		chmod 600 "$ENV_FILE"
		log "$key: generada"
	else
		log "$key: ya tenía valor, no se cambia"
	fi
}

set_if_empty SECRET_KEY "$(rand 64)"
set_if_empty MYSQL_PASSWORD "$(rand 32)"
set_if_empty MYSQL_ROOT_PASSWORD "$(rand 32)"

# DATABASE_URL a partir de las credenciales de MySQL del mismo archivo (red interna, contenedor "mysql")
if grep -qE '^DATABASE_URL=$' "$ENV_FILE"; then
	user="$(env_get MYSQL_USER)"
	db="$(env_get MYSQL_DATABASE)"
	pass="$(env_get MYSQL_PASSWORD)"
	set_if_empty DATABASE_URL "mysql+pymysql://$user:$pass@mysql:3306/$db?charset=utf8mb4"
	unset pass
else
	log "DATABASE_URL: ya tenía valor, no se cambia"
fi

if grep -qE '^SMTP_PASSWORD=$' "$ENV_FILE"; then
	log "Falta SMTP_PASSWORD (contraseña de aplicación de Gmail): pégala con nano $ENV_FILE"
fi

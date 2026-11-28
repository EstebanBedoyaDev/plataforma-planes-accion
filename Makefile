API=apps/api
WEB=apps/web
COMPOSE=docker compose -f infra/docker-compose.yml
PYTHON ?= python
.PHONY: test lint import-check up down schema migrate revision db-shell api web create-admin seed template alerts mail-test e2e e2e-install smoke
test:
	cd $(API) && python -m pytest -q
lint:
	cd $(API) && ruff check . && ruff format --check .
import-check:
	cd $(API) && python -m app.importers.excel_plan $(FILE) $(DATE)
up:
	$(COMPOSE) up -d --wait
down:
	$(COMPOSE) down
schema:
	cd $(API) && python scripts/gen_schema.py > sql/schema_mysql.sql
migrate:
	cd $(API) && alembic upgrade head
revision:
	@test -n "$(MSG)" || (echo 'Uso: make revision MSG="descripción"' && exit 1)
	cd $(API) && alembic revision --autogenerate -m "$(MSG)"
db-shell:
	$(COMPOSE) exec mysql mysql -uplanes -pplanes_dev planes
api:
	cd $(API) && uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
web:
	cd $(WEB) && npm run dev
create-admin:
	cd $(API) && python -m app.cli.create_admin
# Solo desarrollo. Contraseña sin dejarla en el historial:
#   read -rs SEED_PASSWORD && export SEED_PASSWORD && make seed; unset SEED_PASSWORD
seed:
	cd $(API) && python -m app.cli.seed

# Regenera la plantilla oficial del importador (app/importers/plantilla_plan_accion.xlsx, en git)
template:
	cd $(API) && python -m app.cli.build_template

# Job de avisos (cron cada 15 min en producción; a mano en desarrollo). Opciones solo de desarrollo:
#   make alerts ARGS="--fecha 2026-11-23 --ignorar-hora"   ·   make alerts ARGS="--simular"
alerts:
	cd $(API) && python -m app.cli.alerts $(ARGS)

# Correo de prueba de la configuración SMTP, sin datos de la plataforma (la receta no se imprime: lleva la dirección). Fuera de producción solo a un servidor
# local, salvo EXTERNO=1 (p. ej. para probar la cuenta de Gmail antes del despliegue).
mail-test:
	@test -n "$(TO)" || (echo 'Uso: make mail-test TO=persona@example.com [EXTERNO=1]' && exit 1)
	@cd $(API) && python -m app.cli.mail_test --para "$(TO)" $(if $(EXTERNO),--servidor-externo,)

# Pruebas de punta a punta (Playwright, carpeta e2e/). Entorno propio y limpio: MySQL planes_e2e en memoria y Mailpit
# en 127.0.0.1:3307/8026 (infra/docker-compose.e2e.yml); no toca la BD ni la bandeja de desarrollo. Secretos de un solo
# uso generados al vuelo. Opciones de Playwright: make e2e ARGS="--headed" · ARGS="-g notificaciones"
e2e-install:
	cd e2e && npm ci && npx playwright install chromium
e2e:
	PYTHON=$(PYTHON) bash e2e/scripts/run.sh $(ARGS)

# Humo de un despliegue, sin credenciales: HTTPS válido, cabeceras de seguridad, entrada, 401 y healthcheck
smoke:
	@case "$(URL)" in https://*) ;; *) echo 'Uso: make smoke URL=https://… (solo HTTPS)'; exit 1;; esac
	cd e2e && SMOKE_URL="$(URL)" npx playwright test -c playwright.smoke.config.ts

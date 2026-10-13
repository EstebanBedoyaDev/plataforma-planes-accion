API=apps/api
COMPOSE=docker compose -f infra/docker-compose.yml
.PHONY: test lint import-check up down schema migrate revision db-shell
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

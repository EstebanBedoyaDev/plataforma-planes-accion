API=apps/api
.PHONY: test lint import-check up down schema
test:
	cd $(API) && python -m pytest -q
lint:
	cd $(API) && ruff check . && ruff format --check .
import-check:
	cd $(API) && python -m app.importers.excel_plan $(FILE) $(DATE)
up:
	docker compose -f infra/docker-compose.yml up -d
down:
	docker compose -f infra/docker-compose.yml down
schema:
	cd $(API) && python scripts/gen_schema.py > sql/schema_mysql.sql

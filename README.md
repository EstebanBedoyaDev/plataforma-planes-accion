# Plataforma de Planes de Acción

Reemplaza los Excel de "Cronograma de actividades" por departamento (planes de acción RSPO) por una
plataforma con condición automática, evidencias con aprobación, alertas y consolidado de planta.

## Empezar
    cd apps/api && pip install -r requirements.txt
    cp apps/api/.env.example apps/api/.env      # ENV, DATABASE_URL, PLANT_TZ, SECRET_KEY
    make up                                     # MySQL 8.4 + Mailpit (infra/docker-compose.yml)
    make migrate                                # alembic upgrade head sobre la BD `planes`
    make test                                   # dominio, flujo, importador, API, config y migraciones
    make import-check FILE=apps/api/tests/fixtures/real/SSO.xlsx DATE=2026-10-11
    cd apps/api && uvicorn app.main:app --reload   # http://localhost:8000/docs → POST /api/v1/imports/preview

## Base de datos
- `make migrate`: aplica migraciones (`alembic upgrade head`). `make revision MSG="..."`: autogenera una nueva
  desde `app/models.py` (revisarla a mano antes de commitear). `make db-shell`: consola MySQL de `planes`.
- Marcas de tiempo (`created_at`, `audit_log.at`…) en **UTC**: cada conexión fija `time_zone='+00:00'`.
  `PLANT_TZ` solo se usa para calcular "hoy" y para mostrar.
- `ENV=production` exige `DATABASE_URL` y `SECRET_KEY`; sin ellos la API no arranca.
- El test `tests/integration/test_migrations.py` (marca `mysql`) corre contra la BD aislada `planes_test`
  (`TEST_DATABASE_URL`) y la deja vacía. Si no hay MySQL se salta; en CI (`REQUIRE_MYSQL=1`) es obligatorio.
  `infra/mysql-init/` crea `planes_test` solo al crear el volumen; si ya tenías uno, recréalo con
  `docker compose -f infra/docker-compose.yml down -v && make up` (borra los datos locales) o crea la BD como root.

Para que corran los tests con datos reales, copia los Excel del cliente a `apps/api/tests/fixtures/real/`
como `RH.xlsx` y `SSO.xlsx` (esa carpeta está fuera de git).

## Documentos
- `CLAUDE.md`: contexto y reglas para Claude Code.
- `docs/analisis-excel.md`: qué tienen y qué fallan los Excel actuales.
- `docs/reglas-negocio.md`: estado vs. condición, flujo, indicadores, alertas.
- `docs/plan-trabajo.md`: sprints, roles y preguntas para el cliente.
- `apps/api/migrations/`: migraciones Alembic (fuente de verdad del esquema en BD).
- `apps/api/sql/schema_mysql.sql`: DDL de referencia (14 tablas), regenerado con `make schema`.

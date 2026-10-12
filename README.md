# Plataforma de Planes de Acción

Reemplaza los Excel de "Cronograma de actividades" por departamento (planes de acción RSPO) por una
plataforma con condición automática, evidencias con aprobación, alertas y consolidado de planta.

## Empezar
    cd apps/api && pip install -r requirements.txt
    make test                                   # 36 tests (dominio, flujo, importador, API, esquema)
    make import-check FILE=apps/api/tests/fixtures/real/SSO.xlsx DATE=2026-10-11
    cd apps/api && uvicorn app.main:app --reload   # http://localhost:8000/docs → POST /api/v1/imports/preview

Para que corran los tests con datos reales, copia los Excel del cliente a `apps/api/tests/fixtures/real/`
como `RH.xlsx` y `SSO.xlsx` (esa carpeta está fuera de git).

## Documentos
- `CLAUDE.md`: contexto y reglas para Claude Code.
- `docs/analisis-excel.md`: qué tienen y qué fallan los Excel actuales.
- `docs/reglas-negocio.md`: estado vs. condición, flujo, indicadores, alertas.
- `docs/plan-trabajo.md`: sprints, roles y preguntas para el cliente.
- `apps/api/sql/schema_mysql.sql`: DDL de referencia (14 tablas).

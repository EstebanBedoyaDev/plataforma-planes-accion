# Action Plan Platform

Shown to users as **Agroaceite en Acción** (the client's brand: blue `#001A71` and white). The repository and the
code keep their original names.

A web platform that replaces the spreadsheets an RSPO-certified palm-oil mill uses to track its
**audit findings and corrective actions**, one Excel "activity schedule" per department.

In the spreadsheets, status was typed by hand, overdue items were easy to miss and nobody could
see the plant-wide picture. The platform gives each department a living action plan:

- **Automatic condition tracking.** Each action is *on track*, *due soon*, *overdue*,
  *completed late* and so on, calculated every day from its due date. People never set it by hand.
- **Evidence-based completion.** An action only counts as done after a plant approver reviews and
  accepts its evidence. Nobody can approve, reject or cancel their own action.
- **Plant-wide KPIs.** Compliance to date, plan progress and timeliness are shown per plan, per
  department and for the whole plant.
- **Excel importer.** Existing spreadsheets come in through a preview → human confirmation →
  transactional commit flow. It tolerates the different column layouts departments actually use
  and offers an official template for new ones.
- **Full audit trail.** Every write records who changed what and when, with a diff.

> **Status:** in active development, phases 1–7 of 9 done (auth, departments and users, plans and
> actions, KPIs, importer, evidence review, Gantt and calendar views, email and in-app alerts). In progress
> (phase 8): visual dashboards, a third Excel import format with priority-based due dates, plan end dates.
> Phase 9: export and deployment.

## Tech stack

| Layer          | Technology                                                                 |
| -------------- | -------------------------------------------------------------------------- |
| Backend        | Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2                          |
| Database       | MySQL 8.4, Alembic migrations                                              |
| Frontend       | React 19, TypeScript, Vite, TanStack Query, React Router, Mantine          |
| Views          | Own CSS-grid Gantt per plan; FullCalendar 6 (MIT packages) for due dates  |
| Dashboards     | Mantine Charts + Recharts (MIT), lazy-loaded; server-side aggregates       |
| Auth           | JWT in an httpOnly cookie, server-side sessions, Argon2 password hashing   |
| Excel          | openpyxl (import and official template generation)                         |
| Testing        | pytest (unit, API and MySQL integration tests), freezegun; Vitest (web)    |
| Quality / CI   | Ruff, oxlint, TypeScript type-check, GitHub Actions (with a MySQL service) |
| Local infra    | Docker Compose (MySQL + Mailpit), Makefile                                 |

## Engineering highlights

- **Pure domain layer.** Condition, workflow transitions and permissions live in `app/domain/` as
  pure functions. Services handle the database, and routers stay thin. "Today" is always injected
  in the plant's time zone, so date rules are fully testable with fixed dates.
- **Status ≠ condition.** The status a person sets (pending, in progress, in review…) is stored.
  The condition (overdue, due soon…) is always computed and never persisted.
- **Server-driven UI permissions.** The API tells the frontend which actions and transitions each
  user may perform. The UI only hides things and has no permission rules of its own.
- **Hardened login.** Generic error messages and atomic per-email and per-IP rate limiting with
  row locks. Every attempt is logged. Deactivating a user or changing a password revokes all of
  their sessions.
- **Consistent validation errors.** API errors are field-level and Spanish-language, and never
  echo the submitted value back.

## Architecture

```
apps/
  api/                FastAPI backend
    app/domain/       pure business rules (condition, workflow, permissions, dates)
    app/services/     database logic, every write goes through audit_log
    app/routers/      thin HTTP layer
    app/importers/    Excel importer + official template
    migrations/       Alembic (source of truth for the schema)
    tests/            pytest: domain, API, importer, MySQL integration
  web/                React + Vite + TypeScript SPA
infra/                docker-compose: MySQL, Mailpit
docs/                 business rules, Excel analysis, work plan, dev guide (Spanish)
```

## Getting started

Requirements: Python 3.12+, Node 20+, Docker.

```bash
cd apps/api && pip install -r requirements-dev.txt && cd ../..
cp apps/api/.env.example apps/api/.env   # set SECRET_KEY (32+ chars), DATABASE_URL, PLANT_TZ
make up          # MySQL + Mailpit
make migrate     # apply Alembic migrations
make create-admin
make seed        # fictitious demo data (development only)
make api         # http://127.0.0.1:8000 (OpenAPI docs at /docs)

cd apps/web && npm install && cd ../..
make web         # http://localhost:5173
```

Run the checks with `make test` and `make lint` (backend) and `npm run lint && npm run typecheck`
(frontend). The full Spanish development guide is in [`docs/desarrollo.md`](docs/desarrollo.md),
and the business rules are in [`docs/reglas-negocio.md`](docs/reglas-negocio.md).

## Author

**Esteban Bedoya**: software developer, Medellín, Colombia.

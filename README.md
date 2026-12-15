# Action Plan Platform

[![CI](https://github.com/EstebanBedoyaDev/plataforma-planes-accion/actions/workflows/ci.yml/badge.svg)](https://github.com/EstebanBedoyaDev/plataforma-planes-accion/actions/workflows/ci.yml)

Shown to users as **Agroaceite en Acción** (the client's brand: blue `#001A71` and white). The repository and the
code keep their original names.

A web platform that replaces the spreadsheets an RSPO-certified palm-oil mill used to track its
**audit findings and corrective actions**, one Excel "activity schedule" per department.

In the spreadsheets, status was typed by hand, overdue items were easy to miss and nobody could
see the plant-wide picture. The platform gives each department a living action plan:

- **Automatic condition tracking.** Each action is *on track*, *due soon*, *overdue*,
  *completed late* and so on, calculated every day from its due date. People never set it by hand.
- **Approver sign-off.** Owners report progress, but only a plant approver can mark an action as done,
  and nobody can complete, cancel or reopen their own action.
- **Dashboards.** Compliance to date per plan, per department and for the whole plant, with
  per-department gauges, week-by-week compliance, a countdown to the audit, a Gantt view and a calendar.
- **Excel importer.** Existing spreadsheets come in through a preview → human confirmation →
  transactional commit flow. It handles the three column layouts the departments actually use and
  offers an official template for new ones.
- **Contractor compliance.** RSPO critical-supplier questionnaires for the mill's contractors, with
  document review by topic, expiry warnings, follow-up requests by WhatsApp or email and an Excel export
  for the auditors.
- **Email and in-app alerts.** A scheduled job warns each person about overdue and upcoming actions.
- **Full audit trail.** Every write records who changed what and when, with a diff.

> **Status:** in production on Oracle Cloud and in use by the client. Phases 1–10 are done; phase 11
> (dashboard and home-page polish requested by the client) is in progress.

## Screenshots

All screenshots come from the end-to-end test run and show fictitious data. The UI is in Spanish
because the users are.

| Home (approver) | Plant-wide indicators |
| --------------- | --------------------- |
| ![Home page with KPI cards and audit countdown](docs/img/inicio.png) | ![Indicators with flip countdown, status and condition cards and gauges](docs/img/indicadores.png) |

| Action plan: Gantt view | Calendar |
| ----------------------- | -------- |
| ![Action plan with filters and Gantt chart](docs/img/cronograma.png) | ![Calendar of due dates coloured by condition](docs/img/calendario.png) |

| Contractors |
| ----------- |
| ![Contractor summary by category and contractor cards](docs/img/contratistas.png) |

## Tech stack

| Layer          | Technology                                                                 |
| -------------- | -------------------------------------------------------------------------- |
| Backend        | Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2                          |
| Database       | MySQL 8.4, Alembic migrations                                              |
| Frontend       | React 19, TypeScript, Vite, TanStack Query, React Router, Mantine          |
| Views          | Own CSS-grid Gantt per plan; FullCalendar 6 (MIT packages) for due dates   |
| Dashboards     | Mantine Charts + Recharts (MIT), lazy-loaded; server-side aggregates       |
| Auth           | JWT in an httpOnly cookie, server-side sessions, Argon2 password hashing   |
| Excel          | openpyxl (import, export and official template generation)                 |
| Testing        | pytest (unit, API and MySQL integration), Vitest, Playwright end-to-end    |
| Quality / CI   | Ruff, oxlint, TypeScript type-check, GitHub Actions (with a MySQL service) |
| Deployment     | Docker Compose, Caddy (HTTPS, security headers), Oracle Cloud VM           |

## Engineering highlights

- **Pure domain layer.** Condition, workflow transitions and permissions live in `app/domain/` as
  pure functions. Services handle the database, and routers stay thin. "Today" is always injected
  in the plant's time zone, so date rules are fully testable with fixed dates.
- **Status ≠ condition.** The status a person sets (pending, in progress, completed…) is stored.
  The condition (overdue, due soon…) is always computed and never persisted.
- **Server-driven UI permissions.** The API tells the frontend which actions and transitions each
  user may perform. The UI only hides things and has no permission rules of its own.
- **Hardened login.** Generic error messages and atomic per-email and per-IP rate limiting with
  row locks. Every attempt is logged. Deactivating a user or changing a password revokes all of
  their sessions.
- **Tested end to end.** 1,200+ backend tests, frontend unit tests and 60+ Playwright scenarios that
  run against a clean stack with the production Content Security Policy and fail on any console error
  or 5xx response.
- **Safe deployments.** One script pulls, builds, backs up the database, migrates, starts and smoke-tests;
  another rolls back to the previous images. Backups run nightly and can be test-restored into a
  temporary database.

## Architecture

```
apps/
  api/                FastAPI backend
    app/domain/       pure business rules (condition, workflow, permissions, dates)
    app/services/     database logic, every write goes through audit_log
    app/routers/      thin HTTP layer
    app/importers/    Excel importers + official templates
    migrations/       Alembic (source of truth for the schema)
    tests/            pytest: domain, API, importer, MySQL integration
  web/                React + Vite + TypeScript SPA
e2e/                  Playwright end-to-end tests and production smoke test
infra/                docker-compose (development, e2e, production), Caddy, deploy and backup scripts
docs/                 business rules, Excel analysis, work plan, dev and deployment guides (Spanish)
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

Run the checks with `make test` and `make lint` (backend), `npm run lint && npm run typecheck && npm test`
(frontend) and `make e2e` (end to end). The full Spanish development guide is in
[`docs/desarrollo.md`](docs/desarrollo.md), the business rules are in
[`docs/reglas-negocio.md`](docs/reglas-negocio.md) and the deployment guide is in
[`docs/despliegue.md`](docs/despliegue.md).

## Author

**Esteban Bedoya**: software developer, Medellín, Colombia · [GitHub](https://github.com/EstebanBedoyaDev) ·
[LinkedIn](https://www.linkedin.com/in/esteban-cordoba-dev)

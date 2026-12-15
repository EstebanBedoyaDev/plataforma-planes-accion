# Plataforma de Planes de Acción (RSPO y otros)

Nombre visible para el usuario: **Agroaceite en Acción** (marca del cliente, azul `#001A71` y blanco: `apps/web/src/brand.ts`,
`theme.ts`, `mail_templates.APP_NAME`). El repo, el código, la API y la BD conservan sus nombres.

Plataforma web que reemplaza los Excel "CRONOGRAMA DE ACTIVIDADES" de cada departamento de una planta
extractora con certificación RSPO. Cada fila de esos Excel es un **hallazgo de auditoría con su acción
correctiva**, no una tarea genérica. Lee `docs/reglas-negocio.md` antes de tocar dominio, permisos o importador.

## Stack
- `apps/api`: Python 3.12+, FastAPI, SQLAlchemy 2.0, Alembic, MySQL 8, openpyxl, pytest.
- `apps/web`: React + Vite + TypeScript, TanStack Query, React Router, Mantine, FullCalendar (núcleo MIT).
  Gantt propio con CSS grid (planes de ~20-25 filas). NO usar plugins premium de FullCalendar ni dhtmlx < v10.
- `infra/`: docker-compose de desarrollo (mysql, mailpit) y de producción (`docker-compose.prod.yml`: mysql, api y
  caddy; ver `docs/despliegue.md`). Job de alertas como proceso aparte (cron del host), no dentro de uvicorn.

## Comandos
- `make test`: pytest del backend (incluye pruebas con los Excel reales si existen en `tests/fixtures/real/`)
- `make lint`: ruff check + ruff format --check
- `make import-check FILE=ruta.xlsx DATE=2026-10-11`: vista previa del importador por consola (única vía con fecha
  de corte a mano: la API usa siempre "hoy" de la planta) · `make template`: regenera la plantilla oficial
- `make up` / `make down`: servicios locales (MySQL, Mailpit)
- `make api`: uvicorn con reload (127.0.0.1:8000) · `make web`: Vite (0.0.0.0:5173, proxy `/api`) ·
  `make create-admin`: alta de administrador por consola (getpass, mín. 12 caracteres)
- Frontend (`apps/web`): `npm run lint` (oxlint), `npm run typecheck`, `npm test` (Vitest, módulos puros; CI lo
  repite con `TZ` en UTC-5 y UTC-6), `npm run build`; CI los corre en el job `web` (no renombrar el job)
- `make seed`: datos ficticios de desarrollo (se niega con `ENV=production`; idempotente). Contraseña por
  variable, sin dejarla en el historial: `read -rs SEED_PASSWORD && export SEED_PASSWORD && make seed; unset SEED_PASSWORD`
- `make migrate`: `alembic upgrade head` · `make revision MSG="..."`: autogenera migración · `make db-shell`: consola MySQL
- Tests marcados `mysql` (`tests/integration/`, fixtures en su `conftest.py`) usan `TEST_DATABASE_URL`
  (`planes_test`); se saltan sin MySQL, en CI son obligatorios (`REQUIRE_MYSQL=1`)
- `make schema`: regenera `apps/api/sql/schema_mysql.sql` desde los modelos
- `make e2e-install` (una vez) · `make e2e [ARGS="-g …"]`: suite Playwright de `e2e/` contra un entorno propio y
  limpio (`infra/docker-compose.e2e.yml`: MySQL `planes_e2e` en memoria, Mailpit en 1026/8026, API 8100, `vite
  preview` 4173; secretos generados al vuelo; no toca la BD de desarrollo). Falla con errores de consola o 5xx;
  capturas en `e2e/capturas/`. CI: job `E2E` · `make smoke URL=https://…`: humo sin credenciales de un despliegue
- `make alerts`: job de avisos a mano (en producción, cron cada 15 min: `python -m app.cli.alerts`). Solo en desarrollo:
  `make alerts ARGS="--fecha 2026-11-23 --ignorar-hora"`; `ARGS="--simular"` cuenta sin escribir ni enviar. Correos en
  Mailpit (http://localhost:8025) · `make mail-test TO=persona@example.com [EXTERNO=1]`: un correo de prueba SMTP

### Producción (en el servidor, desde `/opt/planes`; guía completa en `docs/despliegue.md`)
- `infra/compose.sh <args>`: `docker compose` de producción con `infra/.env.prod` (600, solo en el servidor) y la
  etiqueta desplegada (`/var/lib/planes/desplegado`): `ps`, `logs api`, `exec api …`
- `infra/gen-secrets.sh`: rellena los secretos vacíos de `.env.prod` sin mostrarlos (Gmail se pega a mano)
- `infra/deploy.sh`: pull → build (imágenes `planes-api`/`planes-web` con el commit) → respaldo → `alembic upgrade
  head` → up → humo · `infra/rollback.sh`: imágenes del despliegue previo, sin reconstruir
- `infra/backup.sh` (cron 08:30 UTC = 02:30 planta; 14 días en `/var/backups/planes`) · `infra/restore.sh --prueba`
  (BD temporal, no toca producción) / `--real <carpeta>`
- Cron del host: `infra/cron.d/planes` (avisos cada 15 min con `compose.sh exec -T api python -m app.cli.alerts`).
  La VM está en UTC. Migraciones siempre como paso explícito; nunca seed en producción.

## Reglas de dominio que NO se negocian
1. **Estado ≠ condición.** `actions.status` (pendiente, en_progreso, en_revision, completada, cancelada) lo cambia
   una persona. La condición (al_dia, por_vencer, vencida, en_revision, cumplida, cumplida_tarde, cancelada) se
   calcula en `app/domain/condition.py` con `today` inyectado. Nunca guardar la condición en BD.
2. **Completada = la marca un Aprobador** (decisión del cliente, 2026-11-28; reglas-negocio §2.2.1). Solo un aprobador
   (`permissions.is_approver`: coordinador de planta o, desde el 2026-12-05, admin) pasa la acción a `completada` con «Marcar cumplida» (o llevando el avance a 100 %), directo, con avance 100, fecha de
   cumplimiento (por defecto hoy de la planta; nunca futura ni anterior al inicio del plan; cuenta para "a tiempo") y nota
   opcional «Cómo se verificó» (máx. 500, visible como las evidencias). Jefes y responsables, avance 0–99 %. Nadie marca
   cumplida, cancela, reabre ni reactiva su propia acción; reabrir y cancelar exigen comentario (`app/domain/workflow.py`,
   `app/domain/completion.py`). Evidencias apagadas con `EVIDENCIAS_HABILITADAS=false` (por defecto): con `true` vuelve el
   flujo anterior (responsable sube → `en_revision` → otro aprobador aprueba; no aprueba ni rechaza quien subió evidencia).
   El admin hace todo lo del Aprobador (ve todos los departamentos sin membresías) y conserva departamentos y usuarios,
   pero nunca es responsable de acciones ni recibe avisos o correos (reglas-negocio §2.1). **Excepción** (2026-12-08,
   reglas-negocio §11.10): la acción de un compromiso de contratista se cierra sola al aceptar el revisor del tema el
   documento (`contractor_commitments.on_accepted`: completada, avance 100, «Verificado en Contratistas»).
3. **Fechas como `DATE`** (sin hora), en la zona horaria de la planta. Nunca usar `date.today()` dentro de la
   lógica de dominio: recibir `today` como parámetro. **Marcas de tiempo (`DateTime`: created_at, updated_at,
   audit_log.at…) siempre en UTC** (`app/db.py` fija `time_zone='+00:00'` por conexión; en Python usar `app.config.utcnow()`, nunca
   `datetime.now()` sin zona); `PLANT_TZ` solo para
   calcular "hoy" (`plant_today()`) y para mostrar.
4. **Toda escritura pasa por un servicio que registra en `audit_log`** (quién, cuándo, diff). Única excepción
   (reglas-negocio §5): el estado de envío y de lectura de `notifications`, cuyo rastro es la propia tabla; los
   avisos nacen dentro de la transacción auditada del cambio o en el job, que deja una entrada por ejecución con
   conteos.
5. **El importador nunca escribe directo:** vista previa → confirmación humana → commit transaccional.
   Debe tolerar los dos perfiles de columnas reales (`hallazgo_accion` de RH, `accion_evidencia` de SSO) más la
   plantilla oficial (encabezados normalizados `N° · Hallazgo · Acción · Evidencia · Responsable · Fecha inicio ·
   Fecha límite · Estado`, con Hallazgo opcional; mapeo fijo por encabezados exactos).
6. `due_date` cambia solo con motivo; `original_due_date` no cambia nunca (mide reprogramaciones).
7. Indicadores: `cumplimiento_a_la_fecha` = completadas / total sin canceladas (decisión del cliente, 2026-11-29; el
   antiguo "avance del plan", ya no hay "exigibles") es el único KPI principal, igual en API, web y correos; sin
   acciones, `null` ("—"). `oportunidad` es secundario. Canceladas no cuentan.

## Convenciones
- Estado actual del repo: dominio puro (`condition.py`, `workflow.py`, `permissions.py`, `dates.py`), importador, modelos, configuración (`app/config.py`, pydantic-settings,
  `apps/api/.env`), sesión (`app/db.py`), Alembic (`apps/api/migrations/`), auth (`app/security.py`,
  `app/deps.py`, `app/services/auth.py`, `app/services/sessions.py`, `app/client_ip.py`, `app/routers/auth.py`),
  `app/services/audit.py`, departamentos y usuarios con alta por invitación (`app/services/departments.py`,
  `users.py`, `invitations.py`, `actors.py`; routers homónimos), planes y acciones
  (`app/domain/plans.py`, `app/services/plans.py`, `actions.py`; routers homónimos), transiciones de estado y lo que
  la UI puede ofrecer (`workflow.available_targets`, `actions.capabilities`), condición e indicadores calculados
  (`app/services/indicators.py`, `app/routers/indicators.py`; "hoy" por `Depends(plant_today_dep)`, que los tests
  fijan con `fixed_today`), importador permanente (`app/importers/excel_plan.py`, `app/services/imports.py`,
  `app/routers/imports.py`: vista previa por departamento → confirmación transaccional; plantilla oficial
  `app/importers/plantilla_plan_accion.xlsx`, `make template`), evidencias y archivo original (`app/storage.py`,
  `app/file_types.py`, `app/ooxml.py`, `app/services/evidences.py`, `app/routers/evidences.py`; descarga del original
  en `GET /plans/{id}/archivo-original`), `make seed` (`app/cli/seed.py`) y en `apps/web`: login,
  ruta protegida, menú, departamentos, usuarios, `/invitacion`, planes (`/planes`, `/planes/:id`: lista, detalle,
  formularios, cambios de estado, chips de condición, tarjetas KPI y evidencias en el detalle de la acción),
  `/indicadores`, `/importar` (tres pasos) e inicio con "Por revisar" y "Mis acciones abiertas" (enlazan a
  `/planes/:id?accion=:id`). Fase 6 (solo lectura): cronograma del plan (`?vista=cronograma`,
  `components/PlanGantt.tsx`; aritmética pura en `src/gantt.ts` y `src/dates.ts`, días enteros en UTC) y calendario
  (`/calendario` con carga diferida, FullCalendar 6.1.22 solo MIT; `app/services/calendar.py`,
  `app/routers/calendar.py`, `GET /api/v1/calendario`). Fase 7 (avisos, reglas-negocio §5): elegibilidad pura
  (`app/domain/alerts.py`), avisos de eventos dentro de la transacción del cambio (`app/services/notifications.py`,
  llamado desde `actions`, `plans` e `imports`), job (`app/services/alerts.py`, `app/cli/alerts.py`: generación diaria
  con marcador `alert_runs`, cerrojo `GET_LOCK`, un correo por persona, tope diario, reintentos, descarte antes de
  enviar), correo (`app/mailer.py` con smtplib, `app/mail_templates.py`, `app/cli/mail_test.py`), alerta de correos
  detenidos (2026-12-08: `app/domain/mail_health.py`, `GET /api/v1/estado-correos`, `alert_runs.stopped_code`,
  `permisos.ver_estado_correos`; web `src/mailHealth.ts`) y campana
  (`app/routers/notifications.py`, `GET /api/v1/notificaciones`; web: `components/NotificationBell.tsx`,
  `src/notifications.ts`). Fase 8: el jefe puede ser responsable de sus acciones (`permissions.can_self_assign`, solo
  al crear); `plans.end_date` (API `fecha_fin`, obligatoria en planes nuevos) y `actions.district/farm/category`
  (sugerencias en `GET /plans/{id}/sugerencias`); importador con perfil `infraestructura` (`INFRA_COLUMNS`), fechas por
  prioridad (`apply_priority_dates`, decisión del importador en la vista previa; la web solo las muestra con
  `src/importDates.ts`) y N° conservados (`assign_sequence`); tableros (`app/domain/dashboard.py`,
  `app/services/dashboards.py`, `app/routers/dashboards.py`: `GET /plans/{id}/tablero`, `GET /tablero`; web
  `components/Dashboard.tsx`, `PlanDashboard.tsx`, `ScopeDashboard.tsx` con carga diferida, `src/dashboard.ts`,
  `@mantine/charts` 9.7.2 + `recharts` 3.10.1, versiones exactas) y tope de 20 acciones por lista en los correos
  (`mail_templates.MAX_LISTED`). Fase 8b: `actions.area` (Infraestructura la llena con su "Responsable"), filtros
  `estado`/`area` y `Filters.scopes` (`GET /tablero?areas=5&areas=5:Área`, unión, solo reduce); `GET /tablero` sin
  `departamento_id` = todo lo visible (`alcance`), sin selector en la web; tarjetas "Por estado"/"Por condición"
  (`statusCards`, `conditionCards`) en lugar de la dona; distrito/finca/categoría/área sin grupo "sin dato" y
  distrito/finca por % de avance (`progressRows`). Cumplimiento directo (2026-11-28): `config.evidences_enabled()`,
  `workflow.is_mark_done`, `actions.completion_note`, `pide_cumplimiento` en `transiciones_disponibles`,
  `funciones.evidencias` en `/auth/me` (web: `useEvidencesEnabled`, `src/completion.ts`,
  `components/CompleteActionModal.tsx`); tests del flujo con evidencias con la fixture `evidences_on`. Rediseño
  (2026-11-29): `departments.kind` (API `tipo`, admin) y `GET /tablero?tipo=`; rutas `/indicadores/areas` e
  `/indicadores/infraestructura`; `permisos.ver_tablero_*`; `CountdownOut.fin`/`plan`; componentes reutilizables
  `KpiCard`, `NavCard`, `PlanCard`, `CountdownCard`, `CountdownFlip` (el tic de 1 s solo ahí) con
  `cards.module.css`; lógica pura en `src/home.ts` y `src/countdown.ts`; íconos `@tabler/icons-react` y fuentes
  `@fontsource/inter`/`public-sans` (versión exacta); `users.get_user` oculta cuentas admin a quien no es admin. Fase 9: pruebas de punta a punta (`e2e/`, `@playwright/test`
  versión exacta; escenarios en `e2e/tests/`, fixtures con la guardia de consola/5xx en `e2e/fixtures.ts`, entorno
  en `e2e/env.ts`) y humo de producción (`e2e/smoke/`). Fase 9a: paquete de despliegue (`apps/api/Dockerfile`,
  `infra/web.Dockerfile`, `infra/docker-compose.prod.yml`, `infra/caddy/`, scripts de `infra/`, `docs/despliegue.md`);
  `requirements.txt` solo producción y `requirements-dev.txt` para desarrollo y CI; con `ENV=production` no hay
  `/docs`, `/redoc` ni `/openapi.json`. Las cabeceras y la CSP viven en `infra/caddy/security-headers.caddy` y
  `vite preview` las aplica: el e2e corre con la CSP de producción. Contraseñas: «Cambiar mi contraseña»
  (`POST /auth/contrasena`, `auth.change_own_password`: mismo cerrojo y conteo que el login, conserva la sesión actual
  con `revoke_all_sessions(except_session_id=…)`; web `/mi-cuenta`) y «Restablecer contraseña» desde Usuarios
  (`POST /users/{id}/restablecer-contrasena`, `users.reset_password`, `permissions.can_reset_password`: hash nulo,
  sesiones revocadas y enlace de invitación nuevo; motivo en `audit_log`). Ajustes del cliente (2026-11-29): una sola
  tarjeta «Cumplimiento a la fecha» tras «N.º de actividades» (`formatRatio`), sin textos de exigibles, «Por estado» sin
  «Total», cuenta regresiva solo con círculos y «Faltan N días · fecha», filtros por tablero (`filterSelects`,
  `sanitizeFilters`: estado y condición solo por tarjetas, con chip visible) y avance por departamento en Áreas
  (`departmentGroups`; sin «completadas y sin completar» desde 2026-12-05). Reprogramar en bloque (2026-12-05):
  `actions.reschedule` (todo o nada, una entrada `update` por acción y otra `reschedule_actions` del plan),
  `POST /plans/{id}/reprogramar`, `PlanOut.reprogramable`, aviso `fechas_cambiadas` (uno por responsable,
  `alerts.PLAN_KINDS`); web `src/reschedule.ts`, `components/RescheduleModal.tsx`. Buscar y filtrar en el detalle del plan
  (2026-12-05): lógica pura en `src/actionFilters.ts` (filtros en la URL, opciones sacadas del plan, «Sin responsable»,
  «Casi listas»), `src/text.ts` (`normalizeText`) y `components/ActionFilterBar.tsx`; lista, cronograma y «Reprogramar»
  usan lo filtrado. Evolución del cumplimiento (2026-12-05, reglas-negocio §4.2): fotos diarias por acción
  (`action_snapshots`, marcador `snapshot_runs`) que toma el job de avisos (`progress_history.take`, rebobinando
  `audit_log`; la primera vez reconstruye con comprobación por plan), series puras en `app/domain/progress_history.py`,
  `GET /plans/{id}/tablero/evolucion` y `GET /tablero/evolucion` (sin filtros de estado ni condición); web
  `src/evolution.ts`, `components/ProgressEvolution.tsx`. Fase 10, contratistas (reglas-negocio §11; los contratistas
  no entran): dominio `app/domain/contractors.py` (categorías, temas, ficha) y permisos `can_*contractor*`/`can_review_topic`
  en `permissions.py` (`Actor.contractor_manager`, `contractor_reviewer`, `reviewer_topics`); marcas en `users`
  (`users.set_contractor_flags`, `PUT /users/{id}/permisos-contratistas`, cierra sesiones) y revisores por tema
  (`contractor_topic_reviewers`, `app/services/contractor_reviewers.py`); `app/services/contractors.py` (ficha y contrato
  PDF), importador `app/importers/excel_contractors.py` + `app/services/contractor_imports.py` (plantilla
  `plantilla_contratistas.xlsx`, `make template`), router `app/routers/contractors.py` (`/api/v1/contratistas`); web
  `src/contractors.ts`, `routes/Contractor*Page.tsx` (carga diferida), `components/ContractorForm.tsx`. Cuestionario
  (§11.5–§11.8): plantilla en código con huella fija (`app/domain/contractor_questionnaire.py`), envíos y archivos
  (`contractor_submissions`, `contractor_files`), `app/services/contractor_answers.py` (responder, subir, revisar,
  bandeja, resumen), avisos `contratistas_por_revisar` (job) y `contratista_rechazado` (evento), config
  `CONTRACTOR_PHONE_COUNTRY_CODE`; web `components/ContractorQuestionnaire.tsx` (`@mantine/dropzone` versión exacta),
  `routes/ContractorReviewPage.tsx` (`/contratistas/revisar`), `components/PdfPreview.tsx` (`pdfjs-dist` versión
  exacta, canvas, carga diferida) y `src/contractorMessages.ts` (wa.me y mailto:). Independiente de
  `EVIDENCIAS_HABILITADAS`. Etapa 2 (2026-12-08): reabrir un aceptado (`contractor_answers.reopen`, estado
  `reabierta`, `permissions.can_reopen_requirement`), «Vence el» de un «Sí» (`contractor_submissions.expires_on`,
  `q.validate_expiry`; vencido = falta, calculado en `q.evaluate(..., today=)`), `por_revisar_propios` en la ficha y
  avisos de vencimiento del job a los gestores (`app/services/contractor_expiries.py`: `contrato_por_vencer`,
  `contrato_vence_hoy`, `documento_por_vencer`). Compromisos como plan de acción (§11.10): `DepartmentKind.CONTRATISTAS`
  (fuera de `INDICATOR_KINDS`: indicadores, `/tablero` sin departamento, resúmenes; gerencia sin marca no lo ve:
  `Actor.contractor_department_ids`, cargado en `actor_of`), `app/domain/contractor_commitments.py` (textos fijos),
  `app/services/contractor_commitments.py` (`on_accepted`, `on_reopened`, `on_contractor_changed`,
  `set_responsible`, `summary`), tablas `contractor_settings` y `contractor_commitments`; en su `audit_log` nunca el
  hallazgo ni la acción. Exportación para auditoría (§11.11): `app/domain/contractor_export.py` (celdas, códigos,
  `safe` contra fórmulas), `app/services/contractor_exports.py` (`GET /contratistas/exportar`,
  `GET /contratistas/{id}/expediente`), `permissions.can_export_contractors`/`can_download_dossier`,
  `permisos.exportar_contratistas` y `expediente_descargable`; web `components/DownloadButton.tsx`. Fase 11: quitar lo subido
  por error (`contractor_answers.withdraw_file`/`withdraw_submission`, estado `retirada` con `q.SUPERSEDED`,
  `permissions.can_withdraw_requirement`, `retirable` en archivo y requisito) y pedir un solo documento
  (`contractorMessages.whatsappLinkFor`/`mailtoLinkFor`). Fase 11, tableros: cuenta regresiva flip
  (`components/CountdownFlip.tsx`; el tic de 1 s solo ahí), velocímetros por departamento (`src/gauge.ts` con
  `GAUGE_BANDS`, `components/GaugeChart.tsx`, `dashboard.departmentGauges`) y «Cumplimiento semana a semana»
  (`evolution.weeklyBars`). Fase 11, inicio: `components/HeroKpiCard.tsx`, `home.roleChip`/`weekDeltaText`/
  `heroLink`/`actionRef`, avatar `src/initials.ts` y «Documentos por revisar» con la regla del aviso
  (`contractor_answers.pending_items_for`, `GET /contratistas/por-revisar/mios`,
  `permissions.can_review_contractors_on_home` → `permisos.revisa_contratistas_inicio`).
  `sql/schema_mysql.sql` es solo
  referencia.
- El rol `coordinador_planta` se muestra al usuario como **"Aprobador"** (`labels.ts` y mensajes de la API); el
  código, la API y la BD conservan `coordinador_planta`. Lo del Aprobador se comprueba con `permissions.is_approver`
  (coordinador de planta o admin); `is_plant_coordinator` queda para lo exclusivo del rol (usuarios que gestiona,
  responsable en cualquier departamento, destinatario de avisos). Crear acciones: `can_create_action` (aprobador
  o jefe del departamento del plan); editarlas sigue en `can_edit_action`; planes e importación, `can_manage_plans`.
- Frontend sin reglas de permisos propias: el menú y los botones salen de `permisos` de `/auth/me`, de
  `gestionable` de cada usuario, de `transiciones_disponibles`/`editable` de planes y acciones y de
  `evidencia_subible`/`descargable`/`retirable`/`archivo_original_descargable` (calculados con `permissions.py`); la UI solo oculta. Códigos internos (roles,
  estados) siempre con etiquetas de `apps/web/src/labels.ts`; errores con `ErrorAlert` (409 con su lista) y
  `fieldErrors` (422 por campo).
- `SECRET_KEY` es obligatoria en TODO entorno (mín. 32): nunca una clave fija de respaldo (`ENV` vale
  `development` por defecto). Tests: `tests/conftest.py`; CI: variable del job. `ENV=production` exige además
  `DATABASE_URL` y `PUBLIC_URL` (base de los enlaces de invitación); sus defaults son solo para desarrollo.
- Rutas protegidas: `user: User = Depends(current_user)` (`app/deps.py`); 401 "Sesión no válida o expirada".
  La sesión vive en `user_sessions` (`jti` del JWT): todo cambio que deba cerrar sesiones (desactivar, cambiar
  contraseña, cambios de permisos futuros) llama a `sessions.revoke_all_sessions` en la misma transacción.
- Login: `authenticate` toma primero el cerrojo de `login_locks` y luego lee; no meter lecturas antes (rompe la
  atomicidad del bloqueo en REPEATABLE READ). `TRUSTED_PROXIES` y `LOGIN_TRUSTED_NETWORKS` son requisito del despliegue.
- Escrituras en `audit_log` solo vía `app/services/audit.record(...)` (sin commit; va en la transacción del cambio).
  Nunca contraseñas, hashes ni tokens en `diff`.
- Tests de API con BD: fixtures `db` (SQLite en memoria, `StaticPool`, `dependency_overrides[get_db]`) y
  `login_as(user)` en `tests/conftest.py`; datos ficticios con `tests/factories.py`.
- Routers delgados; lógica en `app/domain/` (puro, sin BD) y `app/services/` (con BD). Los servicios lanzan
  `app/services/errors.py` (`Forbidden`, `NotFound`, `Conflict`, `Invalid`); `app/main.py` los traduce a HTTP.
  Permisos: `actor_of(user)` (`app/services/actors.py`) → funciones de `permissions.py`.
- Marca: el azul (`azul`, color principal del tema) es solo de diseño. Los colores con significado (condición,
  estado, prioridad, revisión, estado del plan, alertas, avance/cumplimiento y series de gráficos) son explícitos y
  no siguen a la marca; nunca dejar que un indicador con significado herede el color principal.
- Todo texto visible al usuario en español. Código, nombres de variables y commits en inglés o español,
  pero consistentes dentro de cada archivo.
- Tests primero para reglas de fechas y transiciones. Usar fechas fijas (`AS_OF = date(2026, 10, 11)`).
- Migraciones con Alembic; nunca editar una migración ya aplicada en otro entorno. Revisar siempre la autogenerada:
  en MySQL el `downgrade` no debe hacer `drop_index` de índices que sostienen FKs (error 1553).
- 422 de validación: `{"mensaje": "Datos no válidos", "errores": [{"campo", "detalle"}]}` (`app/validation_errors.py`);
  nunca devolver el valor recibido. Validadores propios lanzan `ReglaInvalida` (texto en español, sin el valor);
  cualquier otro `ValueError` sale como "Valor no válido". Errores de servicio (`Invalid` incluido, también 422) y
  del importador siguen como `{"detail": ...}`: no todo 422 trae `errores`. Formularios: marcar campos con
  `ApiError.errores` (`apps/web/src/api.ts`).
- Evidencias y archivos subidos (reglas-negocio §2.4): nombre en disco = UUID bajo `STORAGE_DIR` (obligatoria y
  absoluta con `ENV=production`; en desarrollo `apps/api/storage/`); tipo por contenido (`file_types.detect`, nunca
  extensión ni Content-Type); tope `EVIDENCE_MAX_MB`; siempre `storage.stage(...)` como `with` y `keep()` después del
  commit; servir solo por endpoint autorizado (`attachment`, `nosniff`, `no-store`). El nombre original nunca va a
  logs ni a `audit_log`. Los tests nunca tocan el storage real (fixture autouse `storage_dir`).
- Datos personales (salud, maternidad): mínimo necesario, nunca en logs ni en correos.
- Avisos (§5): nunca el texto de la acción, del hallazgo, de la evidencia ni de comentarios en correos, asuntos ni
  logs; logs del job solo con ids y conteos; de un error SMTP solo el código. Fuera de producción el job solo envía a
  un servidor SMTP local (`mailer.ensure_allowed`). Los tests nunca envían correo (fixture autouse `smtp`,
  `tests/fake_smtp.py`). Un aviso nuevo: `notifications.add` (sin commit) en la transacción del cambio auditado.

## Definición de terminado
Tests nuevos en verde · `make lint` limpio · migración incluida si cambió el modelo · `audit_log` cubierto ·
textos en español · si cambió una regla, actualizado `docs/reglas-negocio.md`.

## Cómo trabajamos con Claude Code
- Historias que tocan modelo, permisos o importador: empezar en **plan mode** y aprobar el plan antes de editar.
- `/feature <historia>`, `/import-check <archivo>`, `/sprint-demo` en `.claude/commands/`.
- Antes de cada PR, pedir revisión al subagente `domain-reviewer` (`.claude/agents/`).
- Ramas `feat/f<fase>-<slug>` (9 fases; fase N = antiguo sprint N−1, ver `docs/plan-trabajo.md`), PRs pequeños,
  squash merge. Cada fase se cierra con el tag `fase-N`.

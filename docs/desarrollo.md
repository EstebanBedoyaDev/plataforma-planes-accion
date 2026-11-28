# Guía de desarrollo — Plataforma de Planes de Acción

Reemplaza los Excel de "Cronograma de actividades" por departamento (planes de acción RSPO) por una
plataforma con condición automática, evidencias con aprobación, alertas y consolidado de planta.

## Empezar
    cd apps/api && pip install -r requirements-dev.txt   # producción + pruebas y lint
    cp apps/api/.env.example apps/api/.env      # ENV, DATABASE_URL, PLANT_TZ, SECRET_KEY (obligatoria)
    python -c "import secrets; print(secrets.token_urlsafe(48))"   # pega el resultado en SECRET_KEY
    make up                                     # MySQL 8.4 + Mailpit (infra/docker-compose.yml)
    make migrate                                # alembic upgrade head sobre la BD `planes`
    make create-admin                           # pide correo, nombre y contraseña (mín. 12) por consola
    read -rs SEED_PASSWORD && export SEED_PASSWORD && make seed; unset SEED_PASSWORD   # datos ficticios (solo desarrollo)
    make test                                   # dominio, flujo, importador, auth, API, config y migraciones
    make import-check FILE=apps/api/tests/fixtures/real/SSO.xlsx DATE=2026-10-11
    make api                                    # uvicorn --reload en http://127.0.0.1:8000 (docs en /docs)
    cd apps/web && npm install && cd ../..
    make web                                    # Vite en http://localhost:5173 (proxy /api → :8000)
    cd apps/web && npm test                     # Vitest: fechas del Gantt y del calendario (sin DOM)

## Autenticación
- `POST /api/v1/auth/login` (`{email, password}`) deja la sesión en una cookie httpOnly `planes_session`
  (JWT, SameSite=Lax, `Secure` con `ENV=production`, dura `SESSION_HOURS`, 8 h por defecto).
  Cada login crea una sesión en `user_sessions` (su id va en el JWT como `jti`). `POST /api/v1/auth/logout`
  revoca solo esa sesión en el servidor y borra la cookie; desactivar un usuario o cambiar su contraseña revoca
  todas (`app/services/sessions.py`). `GET /api/v1/auth/me` devuelve el usuario, sus roles por departamento y `permisos` (qué
  puede ofrecer la UI, calculado en el dominio).
- Error de login siempre genérico ("Correo o contraseña incorrectos"). 5 fallos en 15 min para el mismo
  correo + IP, o 30 desde una misma IP con cualquier correo (`LOGIN_MAX_ATTEMPTS_PER_IP`), dan 429 hasta que
  salen de la ventana. El conteo es atómico (cerrojo de fila en `login_locks`). Cada intento queda en
  `login_attempts` y en `audit_log` (nunca la contraseña).
- Despliegue: define `TRUSTED_PROXIES` (de qué proxy aceptar `X-Forwarded-For`) y `LOGIN_TRUSTED_NETWORKS`
  (redes/NAT de la planta, sin tope por IP). Ver `docs/reglas-negocio.md` §8.
- Rutas protegidas: `Depends(current_user)` de `app/deps.py`.
- `SECRET_KEY` es obligatoria en todos los entornos (mín. 32 caracteres); sin ella la API, Alembic y
  `make create-admin` no arrancan. Los tests usan su propia clave (`tests/conftest.py`).

## Datos de prueba (`make seed`)
- Solo desarrollo: se niega con `ENV=production`. Crea departamentos RH, SSO y CAL, un admin, dos coordinadores
  de planta (titular y suplente), gerencia, un jefe y dos responsables por departamento, una consulta activa de RH (las pruebas e2e entran
  con cada rol) y un usuario con la invitación pendiente (todos `@example.com`), y planes con acciones en todos los estados y condiciones respecto a
  hoy en la planta: vencida, por vencer, al día, en revisión, cumplida, cumplida tarde y cancelada, más una sin
  fecha de inicio (hito en el cronograma) y una reprogramada con motivo (fase 6). Todo pasa por los servicios y queda
  en `audit_log`; las evidencias son archivos ficticios (PDF o PNG generados en código) guardados en `STORAGE_DIR`.
- Una BD ya sembrada no recibe los casos nuevos (el seed no escribe si encuentra sus datos): vacíala para
  volver a sembrar.
- La contraseña de todos sale de `SEED_PASSWORD` (mín. 12). Para que no quede en el historial del shell:
  `read -rs SEED_PASSWORD && export SEED_PASSWORD && make seed; unset SEED_PASSWORD`.
- Es idempotente: si ya existe alguno de sus correos o departamentos, avisa y no crea nada. Si se interrumpe a
  medias, vacía la BD de desarrollo y vuelve a correrlo.

## Frontend y prueba desde el celular
- `make web` levanta Vite en `0.0.0.0:5173`; el proxy envía `/api` a la API, así la cookie es del mismo origen.
  Abre en el celular `http://<IP-de-tu-PC>:5173` (misma red Wi-Fi). La API queda solo en `127.0.0.1`.
- **WSL2**: el celular no ve la IP interna de WSL. Opciones: `networkingMode=mirrored` en `%UserProfile%\.wslconfig`
  (y `wsl --shutdown`), o `netsh interface portproxy add v4tov4 listenport=5173 connectport=5173
  connectaddress=<IP-de-WSL>` como administrador. En ambos casos abre el puerto 5173 en el firewall de Windows.
- Con el repo en `/mnt/c/...` Vite usa polling para detectar cambios (inotify no funciona en discos de Windows).

## Pruebas de punta a punta (`make e2e`)
- Suite de Playwright en `e2e/` (Chromium): login con cada rol, planes y acciones, flujo de evidencias, campana y
  correos del job de avisos, importador, tableros, calendario, cronograma y pantallas a 390 px. Cada escenario falla
  si hay errores en la consola del navegador o respuestas 5xx, y guarda capturas de página completa en
  `e2e/capturas/` (escritorio y 390 px). CI las corre en el job `E2E` de cada PR.
- Una vez: `make e2e-install` (dependencias y Chromium). En WSL/Linux sin las librerías del sistema:
  `cd e2e && sudo npx playwright install-deps chromium`.
- `make e2e` (con el entorno de Python de la API activo; Docker en marcha): levanta un MySQL `planes_e2e` en
  memoria y un Mailpit propios (`infra/docker-compose.e2e.yml`, puertos 3307, 1026 y 8026), migra, siembra los datos
  ficticios, sirve la API en 127.0.0.1:8100 y la web construida (`vite preview`) en 127.0.0.1:4173, corre la suite y
  borra el entorno. **No toca** la BD `planes` ni la bandeja de Mailpit de desarrollo. `SECRET_KEY` y
  `SEED_PASSWORD` se generan al vuelo para cada corrida.
- Opciones: `make e2e ARGS="--headed"`, `ARGS="-g notificaciones"` (un escenario), `E2E_KEEP=1 make e2e` (deja el
  entorno arriba al terminar). Si algo falla: `cd e2e && npx playwright show-trace test-results/<prueba>/trace.zip`
  o `npx playwright show-report`. Las trazas guardan lo que se escribe en el navegador (también la contraseña del
  seed de esa corrida) y las cookies: por eso `SEED_PASSWORD` y `SECRET_KEY` son de un solo uso y nunca se reutilizan
  fuera de `make e2e`; en CI las trazas solo se suben si algo falla.
- Humo de un despliegue, sin credenciales: `make smoke URL=https://planes.example.com`. Comprueba HTTPS válido,
  cabeceras de seguridad (HSTS, `nosniff`, protección de marcos, `Referrer-Policy`; las pone el proxy), que la página
  de entrada carga sin errores, que `/api` responde 401 sin sesión y el healthcheck de la API.

## Base de datos
- `make migrate`: aplica migraciones (`alembic upgrade head`). `make revision MSG="..."`: autogenera una nueva
  desde `app/models.py` (revisarla a mano antes de commitear). `make db-shell`: consola MySQL de `planes`.
- Marcas de tiempo (`created_at`, `audit_log.at`…) en **UTC**: cada conexión fija `time_zone='+00:00'`.
  `PLANT_TZ` solo se usa para calcular "hoy" y para mostrar.
- `SECRET_KEY` es obligatoria siempre; `ENV=production` exige además `DATABASE_URL`. Sin ellas la API no arranca.
- Los tests de `tests/integration/` (marca `mysql`: migraciones y login concurrente) corren contra la BD aislada
  `planes_test` (`TEST_DATABASE_URL`) y la dejan vacía. Si no hay MySQL se salta; en CI (`REQUIRE_MYSQL=1`) es obligatorio.
  `infra/mysql-init/` crea `planes_test` solo al crear el volumen; si ya tenías uno, recréalo con
  `docker compose -f infra/docker-compose.yml down -v && make up` (borra los datos locales) o crea la BD como root.

Para que corran los tests con datos reales, copia los Excel del cliente a `apps/api/tests/fixtures/real/`
como `RH.xlsx` y `SSO.xlsx` (esa carpeta está fuera de git).

## Documentos
- `CLAUDE.md`: contexto y reglas para Claude Code.
- `docs/analisis-excel.md`: qué tienen y qué fallan los Excel actuales.
- `docs/reglas-negocio.md`: estado vs. condición, flujo, indicadores, alertas.
- `docs/plan-trabajo.md`: sprints, roles y preguntas para el cliente.
- `apps/web/`: frontend (Vite + React + TypeScript + Mantine), ver `apps/web/README.md`.
- `apps/api/migrations/`: migraciones Alembic (fuente de verdad del esquema en BD).
- `apps/api/sql/schema_mysql.sql`: DDL de referencia (17 tablas), regenerado con `make schema`.

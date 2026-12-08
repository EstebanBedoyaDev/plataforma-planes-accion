# Plan de trabajo

## Roles del equipo
- **Tú (líder del proyecto):** relación con el cliente, decisiones de negocio, aprobación de planes de Claude Code,
  revisión de PRs, demos.
- **Claude Code (en tu máquina / repo):** implementación por historias con `/feature`, tests, migraciones.
- **Claude (esta conversación):** análisis, diseño, documentos para el cliente, revisión de arquitectura,
  prototipos visuales y verificación independiente.

## Fases (cada una termina en una demo)
Equivalencia: **fase N = antiguo sprint N−1** (fase 1 = sprint 0 … fase 8 = sprint 7). Desde el 2026-11-25 son **9 fases**: la fase 8 es nueva
(tablero, Infraestructura, jefe responsable) y lo que era la fase 8 pasa a ser la fase 9. Los PR y commits ya
fusionados conservan su nombre histórico ("S1 · …"); las ramas nuevas son `feat/f<fase>-<slug>` y cada fase se
cierra con el tag `fase-N`.

| Fase | Entrega demostrable | Aceptación |
|---|---|---|
| 1 | Repo, CI, docker-compose, login, frontend vacío | CI verde; login 200/401 |
| 2 | Departamentos (los crea el admin), usuarios y roles: **coordinador de planta** (rol global, una o más personas: define, asigna y aprueba en todos los departamentos), jefe de departamento (ve su avance), responsable; planes y acciones (CRUD) con atajos de plazo +1/+2/+3 meses + audit_log. **Datos de prueba ficticios** (ver abajo) | cada cambio deja diff en historial; un coordinador de planta crea y asigna acciones en cualquier departamento; el admin no puede aprobar, rechazar, cancelar, reabrir ni reactivar; nadie gestiona su propia acción |
| 3 | Condición calculada (umbral = días de aviso del departamento, 15 por defecto), chips en el plan, tarjetas KPI como en el Excel y página de indicadores por departamento y de planta | los 9 vencidos de SSO aparecen en rojo; cumplimiento a la fecha por plan, departamento y planta |
| 4 | Importador **permanente**: vista previa, elección del departamento (existente), perfiles RH/SSO + **plantilla oficial** descargable (formato `accion_evidencia`), detección explícita de perfil y rechazo, **tabla de alias** persistente por departamento (desconocidos se resuelven en la vista previa), `sha256` y nombre del archivo original, aviso de archivo duplicado; cada importación crea un plan nuevo | RH (20) y SSO (23) importados sin reescribir nada; un archivo con la plantilla oficial se importa en un tercer departamento; un archivo que no encaja se rechaza; reimportar el mismo archivo advierte y crea otro plan solo con confirmación, sin tocar el anterior |
| 5 | Flujo de evidencias: subir → revisar → aprobar/rechazar; almacenamiento de archivos (también el archivo original del importador) | no se puede completar sin evidencia aprobada; un coordinador de planta no aprueba su propia acción |
| 6 | Gantt del plan y calendario | comparación lado a lado con el Excel |
| 7 | Alertas por correo (Gmail, cuenta dedicada) (job diario) + notificaciones en la app | correr el job 2 veces no duplica correos |
| 8 | Tablero visual (plan, departamento, planta), formato de Infraestructura en el importador (fechas por prioridad), campos distrito/finca/categoría, fecha de finalización del plan, el jefe puede ser responsable de sus acciones | Infraestructura (~165 acciones) importado sin rechazos; tableros usables a 390 px |
| 9 | Exportar a Excel/PDF, despliegue (Oracle Cloud Always Free + DuckDNS + Caddy, `docs/despliegue.md`), backups, carga de datos reales, piloto con RH y SSO | restauración de backup probada |
| 10 | Módulo de contratistas, etapa 1 (reglas-negocio §11): registro, contratos, revisores por tema e importador (PR 1); cuestionario CUM-FOR-RSPO-01 v4.0, bandeja «Por revisar», pedir documentos por WhatsApp y correo, avisos y resumen (PR 2) | los ~51 contratistas importados; un revisor de SSO solo revisa SSO; nadie acepta lo que subió |

Ya hecho (antes de la fase 1): análisis de los Excel, reglas de negocio, modelo de datos, importador con 39 tests.

### Decisiones de la reunión con el cliente (2026-10-15)
- Aprobación centralizada en el **coordinador de planta** (todos los departamentos). Jefes de departamento ven su
  avance; responsables ejecutan y suben evidencia. Nadie aprueba su propia acción (ampliado en v0.3: tampoco la
  rechaza, cancela, reabre ni reactiva).
- Plazos variables por acción (normalmente 1 a 3 meses), con atajos +1/+2/+3 meses al crear.
- Importador permanente: cada archivo → plan nuevo en un departamento existente; perfiles RH, SSO y plantilla
  oficial; tabla de alias; archivo original guardado (en la fase 4 solo `sha256` y nombre; el archivo en la fase 5); después
  solo se edita en la plataforma.
- Solo existen los Excel de RH y SSO; no hay archivo maestro. La planta tiene más de 7 departamentos.
- Hasta el despliegue se trabaja con usuarios y correos ficticios; los datos reales se cargan en la fase 9.

### Decisiones del cliente (2026-11-10)
- **Quién crea acciones:** el coordinador de planta y el jefe del departamento del plan. El jefe solo crea (fecha
  límite y responsable, obligatorio para él, al crear); editar y mover la fecha siguen siendo del coordinador de planta. Planes e
  importación: solo el coordinador de planta. Nadie se asigna una acción a sí mismo.
- **"Aprobador":** el rol coordinador de planta se muestra así en la interfaz; código, API y BD no cambian.

### Decisiones del cliente (2026-11-16)
Detalle en `docs/reglas-negocio.md` §2.1 y §2.4 (v0.7).
1. **Gerencia abre las evidencias:** archivo, nombre, quién la subió y comentario de revisión, igual que el jefe. Sus
   descargas quedan en `audit_log`. Consulta, otros miembros y admin siguen sin acceso.
2. **Conservación:** las evidencias y los archivos originales no se borran nunca (sin plazo ni borrado automático).
   Se mantiene "Retirar" para una evidencia pendiente aún no enviada a revisión.
3. **Tipos de archivo:** fotos del teléfono, Word y Excel confirmados; el código no cambia (JPG, PNG, PDF, `.docx`,
   `.xlsx`). HEIC, `.doc`/`.xls` y Office con contraseña siguen rechazados (verificación del piloto).

### Decisiones del cliente (2026-12-05 y 2026-12-07) — fase 10, contratistas (etapa 1)
Detalle en `docs/reglas-negocio.md` §11 (v0.18). Ramas `feat/f10-contratistas-registro` y
`feat/f10-contratistas-cuestionario` (PR apilados).
1. **Sin acceso de los contratistas:** la gestora sube lo que llega por WhatsApp o correo; un revisor por tema
   acepta o rechaza. Menor número de clics.
2. **Roles:** marcas «Gestor de contratistas» y «Revisor de contratistas» en Usuarios (admin o Aprobador; cambiarlas
   cierra sesiones) y pantalla «Revisores por tema» (Legal 1 y 6, Laboral 2, SSO 3, Ambiental 4, Trazabilidad 5).
   Aprobador y admin hacen y revisan todo. Nadie acepta ni rechaza lo que subió. **Gerencia no ve el módulo** salvo
   que se le dé una marca (2026-12-07).
3. **Ficha y categorías:** 7 categorías fijas, varias por contratista con un solo cuestionario; activo/inactivo,
   nada se borra. **Trabajadores = asignados al servicio** (2026-12-07).
4. **Importador:** hoja «Contratistas» del consolidado o plantilla oficial; una **empresa ya registrada se omite y
   se avisa** (2026-12-07); **alcance «servicio general» por defecto** (ajuste al aprobar el plan, 2026-12-07).
5. **Contrato:** PDF que sube solo la empresa, con número y vigencia; lo ven Aprobador, admin, gestores y revisores
   de Legal.
6. **Cuestionario (PR 2):** plantilla versionada en código con nombres cortos; aplicabilidad automática (sección 5
   solo para cadena de suministro o cultivo/extractora; **SSO separado en menos de 10 / 10 o más** trabajadores,
   2026-12-07); Sí con archivos (los tipos de las evidencias; el mismo archivo puede servir para varios requisitos,
   repetido solo se rechaza en el mismo) o **Sí sin archivo con observación obligatoria**; No con fecha de
   compromiso hasta el 31/12/2027; N/A con explicación. Independiente de `EVIDENCIAS_HABILITADAS`.
7. **Revisión, mensajes, avisos y resumen (PR 2):** bandeja con vista previa segura (PDF con `pdfjs-dist` 6.5.438, ≥ 4.2.67,
   en canvas, sin relajar la CSP; archivos con `@mantine/dropzone` 9.7.2 y «Tomar foto»), aceptar o rechazar con motivo y pasar al siguiente; enlaces `wa.me` (código 502 por
   defecto) y `mailto:`; avisos solo con conteos y enlaces; resumen por categoría y por tema.
8. **Fuera (etapa 2):** compromisos como planes de acción, avisos de vencimiento, enlace para el contratista,
   encuesta de 15 preguntas y reabrir un requisito aceptado.

### Decisiones del cliente (2026-12-08) — cierre de la fase 10 antes de desplegar
Cinco PR apilados (react-router, alerta de correos, contratistas etapa 2, compromisos y exportación); detalle en
`docs/reglas-negocio.md` §5.4 y §11.
1. **La planta está en Guatemala** (confirmado): `PLANT_TZ=America/Guatemala`, UTC-6 sin horario de verano.
2. **Alerta de correos:** el 30/11 el envío falló cinco días sin que nadie lo notara. El admin y los Aprobadores ven
   en la app «Los correos no están saliendo desde <fecha>: N pendientes» si hay avisos con el correo pendiente desde
   hace más de 2 horas o la última ejecución del job terminó con el envío detenido.
3. **Los compromisos de contratistas no cuentan** en los indicadores de Áreas ni en el inicio: van aparte, en un
   plan propio con resumen en el módulo Contratistas. Gerencia no ve ese plan (como el módulo, 2026-12-07); la gestora
   responsable sí recibe sus avisos de plazo y las ve en «Mis acciones abiertas» y el calendario.
4. **La acción de un compromiso se cierra sola** cuando el revisor del tema acepta el documento (excepción a «el
   Aprobador marca cumplida»).
5. **Puesta a punto automática:** el Aprobador elige la gestora responsable en «Revisores por tema»; el departamento
   «Contratistas» y su plan se crean solos.
6. **Siguen fuera:** la encuesta de 15 preguntas (hasta que el cliente la pida) y el enlace para que el contratista
   suba sus documentos (en pausa).

### Decisiones del cliente (2026-12-05) — admin, buscar y filtrar, reprogramar en bloque
Detalle en `docs/reglas-negocio.md` v0.15 (y v0.16 con los puntos 1 y 2). Se entregan en dos PR: primero 3 y 4,
después 1 y 2.
1. **Administrador con acceso total:** ve y hace todo lo del Aprobador (todos los departamentos, planes, importar,
   acciones, marcar cumplida, reabrir, cancelar, reactivar, archivo original, nota «Cómo se verificó» y evidencias)
   y conserva lo suyo (departamentos, usuarios, cualquier rol). Siguen: nadie actúa sobre su propia acción ni sobre
   una en la que subió evidencia; el admin no es responsable, no aparece en Usuarios para quien no es admin y no
   recibe avisos ni correos (cuenta de soporte).
2. **Buscar y filtrar acciones en el plan** (Lista y Cronograma): por N.º o texto (sin distinguir tildes ni
   mayúsculas) y por condición, estado, responsable (también «Sin responsable»), área, distrito, finca, categoría y
   prioridad, solo los que tienen datos en el plan; atajo «Casi listas» (abiertas con avance ≥ 90 %, por avance);
   filtros en la URL.
3. **Reprogramar en bloque** las acciones abiertas que se ven, con nueva fecha y motivo obligatorio, en una
   transacción; un aviso por responsable. Uso inmediato: llevar las abiertas de Infraestructura al 22/01/2027.
4. **Sin el gráfico «Por departamento: completadas y sin completar»** en el tablero de Áreas; queda «Avance por
   departamento».

### Decisión del cliente (2026-11-28) — cumplimiento sin evidencias
Detalle en `docs/reglas-negocio.md` §2.2.1 (v0.12). La gente de campo no va a subir archivos: manda la confirmación
por correo y el **Aprobador marca la acción como cumplida** (fecha de cumplimiento y nota «Cómo se verificó»
opcional), directo desde pendiente o en progreso. Jefes y responsables actualizan el avance de 0 a 99 %. Las
evidencias se apagan con `EVIDENCIAS_HABILITADAS=false` (por defecto) sin borrar código, tablas ni archivos. La app
debe ser visual: avance por área para jefes y gerencia (rediseño del inicio y de "Gestión de actividades", siguiente
PR).

### Decisiones del cliente (2026-11-27) — marca
- La app se llama **"Agroaceite en Acción"** y el diseño usa los colores del cliente: azul `#001A71` y blanco
  (logos en `apps/web/public/`). Es solo un cambio visual: los colores con significado no cambian. El repo y el
  código conservan sus nombres. El asunto de los correos pasa a "Agroaceite en Acción: N avisos nuevos".

### Decisiones del cliente (2026-11-24 y 2026-11-25) — fase 8
Detalle en `docs/reglas-negocio.md` v0.9.
1. **El jefe puede ser responsable de sus propias acciones** (al crearlas en un plan de su departamento). Para los
   demás sigue "nadie se asigna una acción a sí mismo"; aprueba siempre otro aprobador.
2. **Fases:** el proyecto pasa a 9. Fase 8 = tablero, formato de Infraestructura y jefe responsable; fase 9 =
   exportar a Excel y PDF, despliegue, datos reales y piloto.
3. **Fechas de Infraestructura según la prioridad:** las filas sin fecha reciben, en la vista previa del importador,
   hoy + días por prioridad (alta 30, media 60, baja 90 por defecto, editables), con tope en la fecha de
   finalización del plan.
4. **Tablero visual para todos los departamentos** (plan, departamento y planta).
5. **Todos los planes reales terminan el 22/01/2027:** es el dato que se cargará como fecha de finalización de cada
   plan en la fase 9 (no se fija en el código).

### Decisiones de la fase 3 (2026-11-11)
Detalle en `docs/reglas-negocio.md` §3 y §4 (v0.5).
1. **Umbral de "por vencer":** los días de aviso del departamento del plan (`departments.warn_days`), ajustables
   por el admin en Departamentos; 15 por defecto en departamentos nuevos. El aviso a 3 días es solo un correo
   adicional de la fase 7; no cambia la condición.
2. **Completada tarde:** cuenta como cumplida en cumplimiento a la fecha y no en oportunidad.
3. **Indicadores de departamento y de planta:** solo con las acciones de planes activos (ni borrador ni cerrados).
4. **La condición nunca se guarda:** se calcula en cada respuesta con hoy = `plant_today()`.

### Decisiones de diseño (v0.3, 2026-10-15)
Detalle en `docs/reglas-negocio.md` v0.3.
1. **Coordinador de planta = rol global** que pueden tener una o más personas (titular y suplente). Cualquiera
   aprueba/rechaza, excepto sus propias acciones. El rol por departamento "coordinador" pasa a **jefe**.
2. **Administrador:** gestiona usuarios, departamentos y configuración; no aprueba, rechaza, cancela, reabre ni
   reactiva.
3. **Archivo original del importador (opción B):** en la fase 4 se guardan `sha256` y nombre original; el archivo se
   adjunta en la fase 5 con el almacenamiento de evidencias.
4. **Plantilla oficial** = perfil `accion_evidencia` con encabezados normalizados (no un tercer perfil), como
   `.xlsx` estático descargable. Detección explícita de perfil y rechazo de lo que no encaje.
5. **Alias de responsables** únicos por (`department_id`, `alias_normalized`), no por planta.
6. **Archivo duplicado** (mismo `sha256`): advertencia en la vista previa con enlace al plan existente; continúa
   solo con confirmación explícita.
7. **Atajos +1/+2/+3 meses** desde `start_date` (por defecto hoy): mismo día del mes destino; si no existe, el
   último día de ese mes (31-ene + 1 → 28/29-feb; 30-abr + 1 → 30-may).
8. **Propia acción:** nadie aprueba, rechaza, cancela, reabre ni reactiva su propia acción (también los
   coordinadores de planta); tampoco aprueba ni rechaza quien subió cualquier evidencia de la acción (en cualquier ciclo, incluidas las
   rechazadas). No se cambia el
   responsable de una acción `en_revision`: primero se rechaza.
9. **Asignación de roles:** un coordinador de planta crea usuarios y asigna solo `responsable`, `jefe` y
   `consulta`; coordinador de planta, `gerencia` y `admin` los asigna solo el admin. Todo cambio de rol revoca las
   sesiones del usuario.
10. **Archivo original del importador:** lo descargan solo los coordinadores de planta (el admin no); cada
    descarga queda en `audit_log`.
11. **`global_role` sigue con un solo valor.** Ser responsable de acciones no es un rol: cualquier usuario activo
    del departamento de la acción puede tenerla asignada; un coordinador de planta activo puede ser responsable en
    cualquier departamento sin pertenecer a él.

### Impacto de las decisiones por fase (decidido)
**Solo sigue abierto el nombre del suplente del coordinador de planta**;
el resto está decidido y asignado a su fase. El resumen semanal (fase 7) y quién crea actividades e importa se
implementan con su propuesta por defecto (ver "Decisiones pendientes del cliente") y solo cambian si el cliente la
rechaza:
- **Fase 2 (antiguo S1) — roles, permisos y datos de prueba.** (hecho)
  - **PR 1 — sin nombres reales en código ni tests:** quitar los nombres reales del docstring de
    `ResponsibleAlias` (`models.py`, usar nombres ficticios) y de `apps/api/tests/test_importer_real_files.py`.
    Ese test corre contra los Excel reales (ignorados por git), así que verifica la **estructura** en vez de
    nombres literales: número de responsables distintos (1 en RH y 1 en SSO), cada fila con responsable, y la
    resolución de alias usando el nombre que devuelve el propio parseo (`unresolved_responsibles`), no uno escrito
    en el test; y que el nombre devuelto venga normalizado (`n == n.strip()`). No se reescribe el historial de git.
  - Modelo: rol global nuevo de coordinador de planta (en `users.global_role`, que sigue con un solo valor por
    usuario; uno o más coordinadores) y
    `user_departments.role` "coordinador" → "jefe". Requiere migración (añadir valor, migrar datos, quitar el
    viejo, con `downgrade`); actualizar los docstrings de `models.py`. Todo cambio de rol registra el diff en
    `audit_log` y revoca las sesiones del usuario afectado (`revoke_all_sessions`, misma transacción).
  - Gestión de usuarios: el coordinador de planta crea usuarios y asigna solo `responsable`, `jefe` y `consulta`;
    coordinador de planta, `gerencia` y `admin` solo los asigna el admin (tests de que el coordinador no puede).
  - **PR 3 — guardas del servicio de usuarios:** no se puede desactivar ni degradar (quitarle `admin` de
    `global_role`) al **último admin activo**, y **nadie se desactiva a sí mismo**. La guarda va en el servicio
    (necesita contar admins activos en BD, no es de `permissions.py`), con tests de ambos casos.
  - Asignación de acciones: el responsable debe ser un usuario activo que pertenezca al departamento de la
    acción (cualquier rol en él), salvo un coordinador de planta activo, que puede serlo en cualquier departamento sin
    pertenecer a él (tests de ambos casos), y **nunca un admin**, aunque tenga membresía (el servicio usa
    `permissions.can_be_responsible`, con test). No se cambia el responsable de una acción `en_revision`: se valida en
    el servicio de acciones (no es una transición de `check_transition`; test: reasignar en `en_revision` → error).
  - Permisos y `app/domain/workflow.py`: hoy deja aprobar, rechazar, cancelar, reabrir y reactivar a
    "coordinador o administrador" (docstring, comentarios y mensaje de error). Pasa a: solo coordinador de planta;
    el admin queda fuera de todas esas transiciones; `actor_is_responsible` bloquea **todas** las transiciones
    reservadas al coordinador (aprobar, rechazar, cancelar, reabrir, reactivar), y quien subió cualquier
    evidencia de la acción (en cualquier ciclo, incluidas las rechazadas) no aprueba ni rechaza (nuevo parámetro,
    p. ej. `actor_uploaded_any_evidence`, calculado en el servicio sobre todas las evidencias de la acción). Tests de transiciones
    primero.
  - Atajos +1/+2/+3 meses desde `start_date` (o `plant_today()` entregado por la API) con la regla de fin de
    mes, como función pura del dominio; tests con fechas límite (31-ene en año bisiesto y no bisiesto, 28-feb,
    31-mar, 30-nov + 3, 31-dic + 1).
  - **Datos de prueba ficticios:** departamentos RH, SSO y uno más; dos coordinadores de planta (titular y
    suplente); jefes, responsables y gerencia; correos solo con el dominio reservado `example.com`. Nunca datos
    reales de personas en el repo ni en los seeds.
- **Fase 3 — umbral "por vencer" e indicadores.** Decidido (ver "Decisiones de la fase 3"): `warn_days` del
  departamento, 15 por defecto; sin migración (la columna no tiene default en la base).
- **Fase 4 — importador.** Hecha (ver `docs/demos/2026-11-12-fase-4.md` y reglas-negocio §9):
  - Detección explícita de perfil: RH y SSO por el contenido de la columna A (≥ 0,7 / ≤ 0,3; la zona dudosa se
    rechaza); la plantilla oficial por sus encabezados exactos (N° · Hallazgo · Acción · Evidencia · Responsable ·
    Fecha inicio · Fecha límite · Estado, Hallazgo opcional), `.xlsx` estático con endpoint de descarga.
  - Departamento elegido en la vista previa (el del archivo es solo sugerencia); `import_batches.department_id`
    obligatorio. `responsible_aliases` único por (`department_id`, `alias_normalized`), con migración.
  - Confirmación transaccional que reanaliza el archivo (mismo `sha256`); aviso de duplicado con enlace y
    aceptación explícita en `audit_log`; filas omitidas con aceptación explícita; descarte sin rastro.
  - Lectura acotada (defusedxml, streaming, 2.000 acciones, 1.000 columnas). Pantalla `/importar`.
- **Fase 5 — evidencias y archivo original.** Hecha (ver `docs/demos/2026-11-15-fase-5.md` y reglas-negocio §2.4
  y §9):
  - Almacenamiento (`app/storage.py`): UUID sin extensión bajo `STORAGE_DIR` (0700/0600), lectura por trozos con
    tope, sha256, temporal y renombre; archivo antes que la fila (se borra si la transacción falla).
  - Tipo por contenido (`app/file_types.py`): PDF, JPG, PNG, `.docx` y `.xlsx` sin macros; nombre visible saneado.
  - Evidencias (`app/services/evidences.py`): sube el responsable (plan activo, acción pendiente o en progreso),
    máx. 10 MB y 10 pendientes, sin archivos repetidos; descargan coordinadores de planta, responsable, quien subió
    y jefe (siempre que vean el departamento; el admin nunca); retira quien subió antes de enviarla a revisión.
    Descargas en `audit_log`, nunca el nombre del archivo.
  - Archivo original de cada importación confirmada, descargable solo por coordinadores de planta.
  - Tope de cuerpo de 1 MB para toda petición (mayor solo en las dos subidas); chunked sin `Content-Length` → 411.
  - Web: evidencias en el detalle de la acción (cámara o archivo, progreso), enlace directo desde "Por revisar",
    botón "Descargar archivo original".
- **Fase 6 — Gantt del plan y calendario.** Hecha (ver `docs/demos/2026-11-16-fase-6.md` y reglas-negocio §10):
  - Ajustes de la fase 5 por respuestas del cliente (2026-11-16): gerencia abre las evidencias; evidencias y
    originales no se borran nunca; tipos confirmados.
  - Cronograma (Gantt) propio con CSS grid en `/planes/:id?vista=cronograma`, de solo lectura y con precisión de día.
  - Calendario `/calendario` (FullCalendar 6.1.22, solo paquetes MIT, carga diferida) y `GET /api/v1/calendario`.
  - Tests de la web con Vitest (fechas en UTC, UTC-5 y UTC-6), con su paso en el job `web` de CI.
  - Pendiente: la comparación lado a lado con el Excel la hace el líder del proyecto en local (nada de eso entra a
    git). FullCalendar 7 aún no tiene `daygrid`/`list` compatibles: revisar la migración más adelante.
- **Fase 7 — avisos por correo y en la app.** Hecha (ver `docs/demos/2026-11-19-fase-7.md` y reglas-negocio §5,
  v0.8):
  - Avisos de plazos al responsable (por vencer con los días de aviso del departamento, faltan 3 días, vence hoy,
    vencida y recordatorio semanal), solo el más urgente; de eventos (asignada, fecha límite cambiada, por revisar,
    aprobada, rechazada) dentro de la transacción del cambio; resúmenes semanales (jefe: su departamento;
    aprobadores y gerencia: consolidado de la planta).
  - Job aparte (`python -m app.cli.alerts`, `make alerts`): una generación por día de la planta desde las 06:30,
    cerrojo `GET_LOCK`, un correo por persona y envío, tope diario (400), reintentos, descarte antes de enviar.
    Correo con `smtplib` (Mailpit en desarrollo; fuera de producción solo servidor local). `make mail-test`.
  - Campana en la cabecera (Popover / Drawer en celular) con consulta cada 60 s.
  - Regla 4 de CLAUDE.md: única excepción para el estado de envío y de lectura de `notifications`.
  - Docker Compose publica MySQL y Mailpit solo en `127.0.0.1`.
- **Fase 8 — tablero visual, formato de Infraestructura y jefe responsable.** (ver `docs/demos/` y reglas-negocio
  v0.9)
  - El jefe puede ser responsable de sus propias acciones (al crearlas); la aprobación sigue en otro aprobador.
  - Campos nuevos: `distrito`, `finca` y `categoria` en la acción; `fecha_fin` en el plan (obligatoria en planes
    nuevos, meta del conteo regresivo). Migración `8d2f6b1e4a07`.
  - Importador: perfil de Infraestructura (encabezado agrupado), fechas por prioridad con tope en la fecha de
    finalización, N° del archivo conservados (las filas sin N° van a continuación del mayor).
  - Tableros por plan (`?vista=tablero`), departamento y planta (`/indicadores`), con filtros y lista del grupo elegido;
    `@mantine/charts` + `recharts` (MIT) con carga diferida.
  - Correos: como máximo 20 acciones por lista y "y N más en la plataforma" (planes de ~165 acciones).
  - Seed: fecha de finalización en sus planes y un plan ficticio estilo Infraestructura (40 acciones).
  - Pendiente: la prueba con los Excel reales en la app la hace el líder del proyecto en local; revisar a 390 px en
    teléfonos reales.
- **Fase 9 — exportar, despliegue y datos reales** (antes fase 8).
  - Hecho: **cumplimiento marcado por el Aprobador** (decisión del 2026-11-28): «Marcar cumplida» con fecha y nota,
    avance 0–99 % para jefes y responsables, evidencias apagadas por bandera (`EVIDENCIAS_HABILITADAS`), migración
    `actions.completion_note`. El e2e corre con las evidencias apagadas, como producción (`completion.spec.ts`; el
    flujo con evidencias, con `EVIDENCIAS_HABILITADAS=true make e2e`).
  - Hecho: **rediseño visual pedido por el cliente** (2026-11-29): inicio por rol con tarjetas de entrada y accesos
    rápidos, «Gestión de actividades» con tarjetas, dos tableros («Áreas» e «Infraestructura», tipo de departamento
    editable por el admin), cuenta regresiva con círculos, Inter y Public Sans autoalojadas, usuarios sin cuentas de
    administrador para quien no lo es. Paso manual al desplegar: marcar Infraestructura como tipo
    «infraestructura» (`docs/despliegue.md`).
  - Hecho: **pruebas de punta a punta automáticas** (`make e2e`, job `E2E` en cada PR, ver `docs/desarrollo.md`):
    login por rol, planes, evidencias, avisos y correos, importador, tableros, calendario, cronograma y 390 px, con
    capturas como artefacto. Seed con una consulta activa (`consulta.rh@example.com`).
  - Hecho (**fase 9a**, paquete de despliegue): VM Oracle Always Free A1 (arm64, Ubuntu 24.04) con Docker Compose
    (MySQL, API y Caddy con HTTPS automático en un subdominio de DuckDNS), cabeceras de seguridad y CSP (las mismas
    con las que corre el e2e), log de acceso sin query string ni cabeceras y con la IP recortada, tope del cuerpo en
    el proxy (subidas 11 MiB, resto 1 MiB), `TRUSTED_PROXIES` solo con la IP fija de Caddy, sin `/docs` en
    producción, avisos y respaldos por cron del host (VM en UTC: respaldo 08:30 UTC = 02:30 planta), respaldo y
    restauración con prueba en BD temporal, `deploy.sh` con respaldo previo, migraciones explícitas y humo, rollback
    sin reconstruir. Guía paso a paso en `docs/despliegue.md`. CI: job "Despliegue (compose + imágenes)".
  - Pendiente del despliegue (lo hace el líder del proyecto en el servidor): crear la VM y el subdominio, la cuenta
    de Gmail dedicada, el primer despliegue, las pruebas de restauración y de reinicio, y la **copia semanal de los
    respaldos al PC** (obligatoria: hoy los respaldos solo están en la misma VM). `LOGIN_TRUSTED_NETWORKS` cuando se
    conozca la IP pública de la planta. Exportar a Excel y PDF e imprimir. Carga de usuarios, departamentos y jefes
    reales (ver "Datos para el despliegue").
  - Pendientes de la fase 7 (avisos):
    - ~~crontab del job cada 15 minutos~~: hecho en la fase 9a (`infra/cron.d/planes`).
    - **Cuenta de Gmail dedicada** con verificación en dos pasos y **contraseña de aplicación** (`SMTP_PASSWORD`;
      Gmail la revoca si cambia la contraseña de la cuenta). Probar con `make mail-test TO=…` antes de activar el cron.
    - **Enviar la invitación de usuario por correo** (hoy el enlace se copia a mano, §8).
    - Purgar avisos antiguos de `notifications` (junto con la purga de `login_attempts` y sesiones, §8).
  - ~~Pendientes de la fase 5~~ (hechos en la fase 9a): `STORAGE_DIR` en los respaldos junto con la BD y el tope de
    cuerpo en el proxy (subidas 11 MiB, resto 1 MiB).
  - `STORAGE_DIR` debe pertenecer al usuario del servicio de la API: la app le aplica `chmod 0700` en cada acceso y,
    si la carpeta no es suya, las descargas responden 500 (y las subidas, 503 "No se pudo guardar el archivo").
  - **El almacenamiento solo crece** (evidencias y originales no se borran nunca, decisión del 2026-11-16):
    dimensionar el disco y los respaldos con margen, y vigilar el espacio libre.
  - Piloto: verificar con teléfonos reales qué entregan la cámara y la galería (HEIC se rechaza; el mensaje debe
    orientar a enviar JPG o PDF).
  - Limpieza periódica (job diario) de temporales `STORAGE_DIR/.tmp/*.part` que deja un proceso caído a mitad de
    una subida, y de archivos huérfanos (sin fila) por un borrado fallido tras retirar una evidencia.

## Definición de MVP para el piloto
RH y SSO usando la plataforma 4 semanas en paralelo al Excel; al final, el Excel se congela.

## Decisiones pendientes del cliente
Cada una con la propuesta por defecto con la que se trabaja mientras el cliente no decida otra cosa:
1. **Suplente del coordinador de planta:** ¿quién es? Propuesta: el cliente nombra a una persona; hasta entonces
   se trabaja con un suplente ficticio.
2. **Resumen semanal:** **implementado en la fase 7 con la propuesta por defecto** (al **jefe**, el de su
   departamento; a los **aprobadores y a gerencia**, un solo resumen consolidado de la planta), pendiente de que el
   cliente lo confirme (reglas-negocio §5.1).

Decididas el 2026-11-16 (ver "Decisiones del cliente (2026-11-16)"): conservación de evidencias y archivos originales
(no se borran nunca) y acceso de gerencia a las evidencias (sí, como el jefe).

## Pendientes sin fase
- Mostrar en la acción el **historial de motivos** (rechazo, cancelación, reapertura, cambio de fecha límite): hoy se
  guardan (`comments`, diff de `audit_log`) pero no se ven en ninguna pantalla.

## Datos para el despliegue (fase 9)
Hasta el despliegue se trabaja con usuarios y correos ficticios; en la fase 9 se cargan los datos reales:
1. Lista de usuarios con nombre, correo y rol.
2. Departamentos y sus jefes.
3. A quién corresponden los nombres cortos de los Excel (¿ejecutan o coordinan?).
4. De qué auditoría salen los hallazgos (inicial, anual, interna), fecha de la reunión de cierre y cuáles son NC
   mayores.
5. Fecha de la próxima auditoría.

## Levantamiento
Resuelto (2026-11-11):
- Completada tarde: cuenta como cumplida en cumplimiento a la fecha, no en oportunidad (fase 3).
- **Correo:** Gmail, con una cuenta dedicada y contraseña de aplicación; se configura en la fase 7.
- **Hosting:** lo elegimos nosotros y se decide en la fase 9. Opciones: un VPS de 2 GB (cerca de 15 USD al mes
  con respaldos) o un equipo del cliente.
- **Contacto de TI del cliente:** se define después de la presentación al cliente.
- **Conservación de evidencias (2026-11-16):** no se borran nunca. Tipos: fotos del teléfono, Word y Excel.

Abiertas:
1. ~~¿País de la planta?~~ Guatemala, confirmado el 2026-12-08 (zona horaria `America/Guatemala`).
2. ¿Tamaño típico de las evidencias (fotos, PDF)? (para dimensionar el disco: no se borran nunca)
3. ¿Soporte mensual después de la entrega? ¿Quién paga el hosting después de la entrega?

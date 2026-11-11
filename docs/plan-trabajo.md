# Plan de trabajo

## Roles del equipo
- **Tú (líder del proyecto):** relación con el cliente, decisiones de negocio, aprobación de planes de Claude Code,
  revisión de PRs, demos.
- **Claude Code (en tu máquina / repo):** implementación por historias con `/feature`, tests, migraciones.
- **Claude (esta conversación):** análisis, diseño, documentos para el cliente, revisión de arquitectura,
  prototipos visuales y verificación independiente.

## Sprints (1 semana; cada uno termina en una demo)
| # | Entrega demostrable | Aceptación |
|---|---|---|
| 0 | Repo, CI, docker-compose, login, frontend vacío | CI verde; login 200/401 |
| 1 | Departamentos (los crea el admin), usuarios y roles: **coordinador de planta** (rol global, una o más personas: define, asigna y aprueba en todos los departamentos), jefe de departamento (ve su avance), responsable; planes y acciones (CRUD) con atajos de plazo +1/+2/+3 meses + audit_log. **Datos de prueba ficticios** (ver abajo) | cada cambio deja diff en historial; un coordinador de planta crea y asigna acciones en cualquier departamento; el admin no puede aprobar, rechazar, cancelar, reabrir ni reactivar; nadie gestiona su propia acción |
| 2 | Condición calculada, tabla del plan con chips, tarjetas KPI como en el Excel | los 9 vencidos de SSO aparecen en rojo |
| 3 | Importador **permanente**: vista previa, elección del departamento (existente), perfiles RH/SSO + **plantilla oficial** descargable (formato `accion_evidencia`), detección explícita de perfil y rechazo, **tabla de alias** persistente por departamento (desconocidos se resuelven en la vista previa), `sha256` y nombre del archivo original, aviso de archivo duplicado; cada importación crea un plan nuevo | RH (20) y SSO (23) importados sin reescribir nada; un archivo con la plantilla oficial se importa en un tercer departamento; un archivo que no encaja se rechaza; reimportar el mismo archivo advierte y crea otro plan solo con confirmación, sin tocar el anterior |
| 4 | Flujo de evidencias: subir → revisar → aprobar/rechazar; almacenamiento de archivos (también el archivo original del importador) | no se puede completar sin evidencia aprobada; un coordinador de planta no aprueba su propia acción |
| 5 | Gantt del plan y calendario | comparación lado a lado con el Excel |
| 6 | Alertas por correo (job diario) + notificaciones en la app | correr el job 2 veces no duplica correos |
| 7 | Exportar a Excel/PDF, despliegue, backups, carga de datos reales, piloto con RH y SSO | restauración de backup probada |

Ya hecho (sprint −1): análisis de los Excel, reglas de negocio, modelo de datos, importador con 39 tests.

### Decisiones de la reunión con el cliente (2026-10-15)
- Aprobación centralizada en el **coordinador de planta** (todos los departamentos). Jefes de departamento ven su
  avance; responsables ejecutan y suben evidencia. Nadie aprueba su propia acción (ampliado en v0.3: tampoco la
  rechaza, cancela, reabre ni reactiva).
- Plazos variables por acción (normalmente 1 a 3 meses), con atajos +1/+2/+3 meses al crear.
- Importador permanente: cada archivo → plan nuevo en un departamento existente; perfiles RH, SSO y plantilla
  oficial; tabla de alias; archivo original guardado (en S3 solo `sha256` y nombre; el archivo en S4); después
  solo se edita en la plataforma.
- Solo existen los Excel de RH y SSO; no hay archivo maestro. La planta tiene más de 7 departamentos.
- Hasta el despliegue se trabaja con usuarios y correos ficticios; los datos reales se cargan en S7.

### Decisiones del cliente (2026-11-10)
- **Quién crea acciones:** el coordinador de planta y el jefe del departamento del plan. El jefe solo crea (fecha
  límite y responsable, obligatorio para él, al crear); editar y mover la fecha siguen siendo del coordinador de planta. Planes e
  importación: solo el coordinador de planta. Nadie se asigna una acción a sí mismo.
- **"Aprobador":** el rol coordinador de planta se muestra así en la interfaz; código, API y BD no cambian.

### Decisiones de diseño (v0.3, 2026-10-15)
Detalle en `docs/reglas-negocio.md` v0.3.
1. **Coordinador de planta = rol global** que pueden tener una o más personas (titular y suplente). Cualquiera
   aprueba/rechaza, excepto sus propias acciones. El rol por departamento "coordinador" pasa a **jefe**.
2. **Administrador:** gestiona usuarios, departamentos y configuración; no aprueba, rechaza, cancela, reabre ni
   reactiva.
3. **Archivo original del importador (opción B):** en S3 se guardan `sha256` y nombre original; el archivo se
   adjunta en S4 con el almacenamiento de evidencias.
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

### Impacto de las decisiones por sprint (decidido)
**Solo siguen abiertos el umbral de avisos (15 y 3 días) y el nombre del suplente del coordinador de planta**;
el resto está decidido y asignado a su sprint. El resumen semanal y quién crea actividades e importa se
implementan con su propuesta por defecto (ver "Decisiones pendientes del cliente") y solo cambian si el cliente la
rechaza:
- **S1 — roles, permisos y datos de prueba.**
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
  - El comentario de `Department.warn_days` ("umbral propio") queda sujeto al umbral pendiente (S2/S6).
- **S2 — umbral "por vencer".** Avanza con el valor provisional (`warn_days` = 7) hasta que el cliente confirme
  15 y 3 días.
- **S3 — importador.**
  - Detección explícita de perfil: hoy `detect_profile` nunca rechaza (si duda, cae en `accion_evidencia`); pasa
    a rechazar lo que no encaje. RH y SSO comparten encabezados, así que se siguen distinguiendo por el contenido
    de la columna A; la plantilla se reconoce por sus encabezados exactos (§9). La plantilla es un `.xlsx` estático con encabezados `accion_evidencia`
    normalizados y un endpoint de descarga (sin perfil nuevo).
  - El departamento deducido del archivo pasa a ser solo una sugerencia; al confirmar,
    `import_batches.department_id` es obligatorio.
  - Cambio de modelo: `responsible_aliases` único por (`department_id`, `alias_normalized`) en vez de
    `alias_normalized` único en la planta. Requiere migración.
  - Guardar `sha256` y nombre original; aviso de duplicado con enlace al plan existente y confirmación explícita
    registrada en `audit_log`.
- **S4 — evidencias y archivo original.** El almacenamiento seguro de archivos (UUID en disco, MIME/tamaño,
  endpoint autorizado) se construye aquí y también adjunta el archivo original de las importaciones de S3. El
  archivo original lo descargan solo los coordinadores de planta (el admin no) y cada descarga queda en
  `audit_log`. Aprobación de acciones del coordinador de planta por otro coordinador de planta; quien subió cualquier
  evidencia de la acción (en cualquier ciclo, incluidas las rechazadas) no la aprueba ni la rechaza.
- **S6 — alertas.** Depende del umbral pendiente (propuesta 15 y 3 días). Resumen semanal con la propuesta por
  defecto (jefe y coordinadores de planta) mientras el cliente no diga otra cosa.
- **S7 — datos reales.** Carga de usuarios, departamentos y jefes reales (ver "Datos para el despliegue").

## Definición de MVP para el piloto
RH y SSO usando la plataforma 4 semanas en paralelo al Excel; al final, el Excel se congela.

## Decisiones pendientes del cliente
Cada una con la propuesta por defecto con la que se trabaja mientras el cliente no decida otra cosa:
1. **Suplente del coordinador de planta:** ¿quién es? Propuesta: el cliente nombra a una persona; hasta entonces
   se trabaja con un suplente ficticio.
2. **Umbral de avisos:** propuesta, avisos a **15 y a 3 días** del vencimiento. Falta precisar qué
   marca cada uno (condición `por_vencer` o solo correo) y si es de planta o por departamento (§3). Provisional en
   el código: 7 días.
3. **Resumen semanal por departamento:** propuesta, al **jefe del departamento y al coordinador de planta**.

## Datos para el despliegue (S7)
Hasta el despliegue se trabaja con usuarios y correos ficticios; en S7 se cargan los datos reales:
1. Lista de usuarios con nombre, correo y rol.
2. Departamentos y sus jefes.
3. A quién corresponden los nombres cortos de los Excel (¿ejecutan o coordinan?).
4. De qué auditoría salen los hallazgos (inicial, anual, interna), fecha de la reunión de cierre y cuáles son NC
   mayores.
5. Fecha de la próxima auditoría.

## Levantamiento (abiertas)
1. ¿Una acción completada tarde cuenta como cumplida?
2. ¿Servidor propio o nube? ¿Quién paga y administra el hosting después de la entrega?
3. ¿Correo corporativo (SMTP / Microsoft 365 / Google)?
4. ¿País de la planta? (define la ley de datos personales y la zona horaria).
5. ¿Cuánto tiempo hay que conservar las evidencias? ¿Tamaño típico (fotos, PDF)?
6. ¿Soporte mensual después de la entrega?

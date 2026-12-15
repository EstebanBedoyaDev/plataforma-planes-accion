# Reglas de negocio

Estado: **v0.19** (v0.2: decisiones de la reunión con el cliente; v0.3: decisiones de diseño que cierran los
pendientes de v0.2; ambas registradas el 2026-10-15; v0.4: el cliente decide quién crea acciones y el nombre
visible "Aprobador", 2026-11-10; v0.5: umbral de "por vencer" e indicadores, 2026-11-11; v0.6: evidencias y archivo original, 2026-11-15; v0.7: gerencia abre las evidencias, conservación y tipos confirmados por el
cliente, y vistas de solo lectura de la fase 6 (§10), 2026-11-16; v0.8: avisos por correo y en la app (§5), 2026-11-19; v0.9: el jefe puede ser responsable de sus acciones, campos
distrito/finca/categoría, fecha de finalización del plan, tableros y formato de Infraestructura del importador,
2026-11-24/25; v0.10: ajustes del tablero pedidos por el cliente — tarjetas por estado y condición, área y filtro
"Área", desgloses solo con datos, 2026-11-26; v0.11: cambiar la propia contraseña y restablecer la de otra persona
(§8), 2026-11-28; v0.12: el cliente decide que el Aprobador marca las acciones como cumplidas, sin evidencias, que
quedan apagadas (§2.2.1), 2026-11-28; v0.13: rediseño pedido por el cliente — dos tableros por tipo de departamento,
tarjetas por condición, cuenta regresiva hasta las 23:59:59 de la planta y lista de usuarios sin administradores para
quien no lo es (§2.1, §4.1), 2026-11-29; v0.14: ajustes del cliente — cumplimiento a la fecha = completadas /
total, una sola tarjeta, cuenta regresiva mínima, filtros por tablero y barras por departamento en Áreas (§4, §4.1),
2026-11-29; v0.15: reprogramar en bloque (§1.1, §5.1) y sin el gráfico «Por departamento: completadas y sin
completar» en Áreas (§4.1), 2026-12-05; v0.16: el administrador actúa como Aprobador (§2.1) y buscar y filtrar acciones
en el detalle del plan (§10), 2026-12-05; v0.17: evolución diaria del cumplimiento — fotos diarias por acción,
reconstrucción desde `audit_log` y gráfico en los tableros (§4.2, §5.4, §5.6), 2026-12-05; v0.18: módulo de
contratistas, etapa 1 — registro, contratos, revisores por tema y cuestionario RSPO (§11), 2026-12-05 y 2026-12-07; v0.19: avisos de temas sin revisor a los coordinadores (§11.8), 2026-12-08; v0.20: alerta en la app cuando los correos no salen (§5.4), 2026-12-08; v0.21: contratistas, etapa 2 — reabrir un requisito, «Por revisar» por revisor y vencimientos (§11.5, §11.6, §11.8), 2026-12-08; v0.22: compromisos de contratistas como plan de acción (§11.10, §2.2.1, §2.1, §4), 2026-12-08; v0.23: exportación de contratistas para auditoría (§11.11), 2026-12-08). El proyecto se organiza
en **9 fases** (fase 9 = exportar, despliegue, datos reales y piloto) (fase N = antiguo sprint N−1; las referencias "S1"… de este documento son históricas). Los puntos marcados ❓ siguen abiertos; los marcados
**PENDIENTE** los debe decidir el cliente: no se implementa una solución propia (como mucho, la propuesta por
defecto o el valor provisional que se indique). La numeración de secciones se conserva porque el código cita `§8`.

## 0. Contexto de la planta
- La planta tiene **más de 7 departamentos**. Hoy solo existen los Excel de **RH** y **SSO**; **no hay** archivo
  maestro "CRONOGRAMA … RSPO - PLANTA". Los demás departamentos empezarán sus planes en la plataforma o con la
  plantilla oficial del importador (§9).

## 1. Qué es una acción
Una fila del Excel actual. Campos separados (en Excel se mezclaban según el departamento):

| Campo | Significado | RH hoy | SSO hoy |
|---|---|---|---|
| `finding` | Hallazgo / no conformidad detectada | col. "Actividades" | (vacío) |
| `action_text` | Qué se hará para corregirlo | col. "Evidencia esperada" | col. "Actividades" |
| `expected_evidence` | Qué documento demuestra el cierre | (vacío) | col. "Evidencia esperada" |

Opcionales: `finding_type` (NC mayor, NC menor, observación, NC interna, mejora), cláusula de la norma
(p. ej. RSPO P&C 2018 · 6.2.2), prioridad, avance manual.

**Agrupadores (fase 8):** `distrito`, `finca` y `categoria`, opcionales, texto corto (máx. 100 caracteres; se
quitan los espacios sobrantes; vacío = sin dato). Vienen del formato de Infraestructura (§9) y alimentan los
tableros (§4). El formulario sugiere los valores ya usados en el departamento (`GET /plans/{id}/sugerencias`, para
quien crea o edita acciones del plan) y se editan como el resto de campos (con diff en `audit_log`).
**Área (fase 8b, 2026-11-26):** `area`, con las mismas reglas (opcional, máx. 100, espacios sobrantes fuera,
sugerencias). La llena el perfil `infraestructura` del importador con su columna "Responsable" (§9) y alimenta el
filtro "Área" de los tableros (§4.1).

### 1.1 Plazo
- El plazo es **variable por acción** (normalmente de 1 a 3 meses); no hay un plazo fijo por departamento ni por
  tipo de hallazgo (los plazos RSPO de §6 son solo referencia).
- Al crear una acción, la interfaz ofrece atajos **+1 / +2 / +3 meses** que llenan
  `due_date`; el valor queda editable antes de guardar. Es solo una ayuda de captura: lo guardado es la fecha.
- Los atajos cuentan **desde `start_date`**; si está vacía, desde hoy en la planta (`plant_today()`, entregado
  por la API; nunca la fecha del navegador). La suma de meses es una función pura del dominio, sin reloj.
- Fin de mes: si el día no existe en el mes destino, se usa el **último día de ese mes** (31-ene + 1 mes →
  28-feb, o 29-feb en año bisiesto; 31-mar + 1 mes → 30-abr).
- Después de creada, `due_date` cambia solo con motivo; `original_due_date` no cambia nunca.
- **Reprogramar en bloque (decidido por el cliente, 2026-12-05):** en el detalle del plan, quien puede editar acciones
  usa «Reprogramar» sobre las acciones **abiertas** que se ven con los filtros actuales: una nueva fecha límite y un
  motivo obligatorio para todas, en **una sola transacción** (todo o nada). Caso de uso: llevar todas las actividades
  abiertas de Infraestructura al 22/01/2027.
  - Cada acción queda como un cambio de fecha normal: mismo permiso que editarla (`can_edit_action`: no las propias),
    mismas validaciones (fecha de inicio ≤ fecha límite; plan en borrador o activo, nunca cerrado), el motivo en el
    diff de su entrada de `audit_log` y `original_due_date` sin cambios. Una entrada más, del plan
    (`reschedule_actions`), lista las acciones movidas, la fecha y el motivo.
  - Las completadas y canceladas no se tocan: la interfaz no las envía y dice cuántas quedan fuera; si llegan, la
    API rechaza todo con 409 y la lista, igual que una acción propia (en el cambio individual esta es un 403). Una
    acción de otro plan o inexistente: 422, sin cambios. Las que ya tienen esa fecha no cambian ni se auditan.
  - La API dice si se ofrece el botón (`reprogramable` del plan); qué acciones entran, el `editable` de cada una.
    `POST /api/v1/plans/{id}/reprogramar` (`actions.reschedule`).
  - Avisos: **uno por responsable** con cuántas acciones se reprogramaron y la fecha nueva (§5.1), no uno por acción.

## 2. Roles, aprobación y estado

### 2.1 Roles (aprobación centralizada)
| Rol | Alcance | Qué hace |
|---|---|---|
| **Coordinador de planta** (`global_role`; en la interfaz, **"Aprobador"**) | todos los departamentos | crea planes, importa, crea y edita acciones, las asigna a responsables y, junto con el admin (2026-12-05), es quien **marca cumplidas** (§2.2.1), aprueba, rechaza, cancela, reabre o reactiva acciones |
| Gerencia (`global_role`) | todos los departamentos (salvo el de compromisos de contratistas si no tiene marca de contratistas, §11.10) | consulta en lectura de todos los departamentos y **abre las evidencias** (archivo, nombre, quién la subió y comentario de revisión, igual que el jefe; decidido por el cliente, 2026-11-16, §2.4) |
| Administrador (`global_role`) | todos los departamentos | **todo lo del coordinador de planta** (decidido por el cliente, 2026-12-05: crea y edita planes, importa, crea y edita acciones, marca cumplidas, aprueba, rechaza, cancela, reabre y reactiva, descarga el archivo original y ve evidencias y la nota «Cómo se verificó») y además gestiona usuarios, departamentos y configuración y asigna cualquier rol; **nunca** es responsable de acciones ni recibe avisos |
| Jefe de departamento (rol por departamento) | su departamento | ve el avance de su departamento y **crea acciones** en sus planes (fija la fecha límite y el responsable, obligatorio, al crear; puede elegirse **a sí mismo**); después no las edita ni cambia su fecha |
| Consulta (rol por departamento) | su departamento | solo lectura |
| Responsable (rol por departamento) | su departamento | miembro operativo; como cualquier usuario activo del departamento (salvo un admin), puede tener acciones de ese departamento |

- **`global_role` tiene un solo valor por usuario** (`admin`, `gerencia`, coordinador de planta o `usuario`):
  nadie es a la vez admin y coordinador de planta.
- **Coordinador de planta** lo pueden tener **una o más personas** (titular y suplente). **Cualquier**
  coordinador de planta actúa en todos los departamentos, **excepto sobre sus propias acciones**: esas las
  gestiona otro coordinador de planta.
  Eso incluye editar sus campos (hallazgo, fechas, prioridad, responsable…) y asignárselas: un coordinador no
  se asigna una acción a sí mismo ni edita una de la que es responsable; sí actualiza su avance como responsable
  (`can_edit_action`, `can_update_progress` en `app/domain/permissions.py`).
- Con esto se resuelve quién aprueba cuando el titular está ausente (el suplente) y quién aprueba las acciones
  del propio coordinador (el otro), **sujeto a que el cliente nombre al suplente** (PENDIENTE, ver
  `plan-trabajo.md`). Mientras haya un solo coordinador de planta, sus propias acciones no se pueden aprobar,
  rechazar, cancelar, reabrir ni reactivar por otro coordinador; desde el 2026-12-05 puede hacerlo un admin (abajo).
- El rol por departamento que se llamaba "coordinador" se llama **jefe** (consulta el avance y crea acciones de su
  departamento; no las edita ni aprueba). La migración de S1 renombró los datos existentes.
- **Nombre visible "Aprobador" (decidido, 2026-11-10):** el rol global coordinador de planta se muestra al usuario
  como **"Aprobador"** (etiquetas de `apps/web/src/labels.ts` y textos de error de la API). Es solo el nombre
  visible: código, API y base de datos conservan `coordinador_planta`, y en este documento se sigue llamando
  "coordinador de planta".
- **El administrador actúa como Aprobador (decidido por el cliente, 2026-12-05; reemplaza la regla anterior, que solo
  le dejaba ver los departamentos donde tenía membresía).** Ve todos los departamentos sin membresías y puede todo lo
  que puede un coordinador de planta (`permissions.is_approver`: coordinador de planta o admin activo), con las mismas
  salvedades: nadie marca cumplida, aprueba, rechaza, cancela, reabre ni reactiva su propia acción, ni una de la que
  subió evidencia. Sigue siendo la cuenta de soporte: **nunca es responsable** de acciones (no se asigna ni aparece en
  la lista de posibles; por eso no sube ni retira evidencias), **no recibe avisos ni correos** (ni «por revisar» ni
  resúmenes, aunque tenga membresía de jefe) y sigue oculta en Usuarios para quien no es admin. Su menú y su inicio
  son los del Aprobador más Departamentos y Usuarios (salen de `permisos` de `/auth/me`). Todo lo que hace queda en
  `audit_log` con su usuario, como para cualquier otro actor.
- **Usuario inactivo: ningún permiso** (ni ver, ni gestionar, ni ser responsable de acciones nuevas).
- **Cuentas de administrador (decidido por el cliente, 2026-11-29):** la API **no devuelve** cuentas `admin` a quien no
  es administrador: no salen en la lista de Usuarios del coordinador de planta y cualquier petición sobre una (ver,
  editar, desactivar, restablecer…) responde **404** (`users.get_user`, regla del servicio). La lista de Usuarios
  muestra por defecto solo los **activos** (también con invitación pendiente); el filtro de estado deja ver los
  inactivos.
  Límite conocido: al crear un usuario con un correo ya registrado (también el de un admin) la API responde «Ya existe un
  usuario con el correo…»; el correo es único y ese aviso es necesario para el alta, así que confirma que el correo
  existe, sin mostrar la cuenta.
- **Gestión de usuarios:** el admin crea, edita y desactiva a cualquier usuario. El coordinador de planta solo a
  usuarios con `global_role` = `usuario`, nunca a un admin, a gerencia ni a otro coordinador de planta. No se
  puede desactivar ni degradar al **último admin activo**, y **nadie se desactiva a sí mismo** (guarda del
  servicio de usuarios).
- **No se desactiva a nadie, ni se le quita una membresía, ni se le cambia el rol global** (p. ej. a admin, o de
  coordinador de planta a `usuario`) si con el cambio ya no podría ser responsable de alguna de sus acciones
  abiertas (pendiente, en progreso o en revisión). El error lista esas acciones: primero se reasignan.
- **Departamentos:** solo el admin los crea, edita y desactiva (con diff en `audit_log`). No se desactiva un
  departamento con planes en borrador o activos, ni con acciones abiertas: el error (409) lista esos planes y
  acciones. El admin ve el catálogo completo de departamentos (también los inactivos) para gestionarlo. Los demás ven los departamentos activos que les permite `can_view_department`.
- Reglas implementadas en `app/domain/permissions.py` (puro) y aplicadas en `app/services/users.py` y
  `app/services/departments.py`.
- **Ser responsable de una acción no es un rol:** se puede asignar una acción a cualquier usuario activo que
  pertenezca al departamento de la acción (con cualquier rol en él). Un **coordinador de planta** activo puede ser
  responsable en **cualquier** departamento sin pertenecer a él. Un **admin nunca** puede ser responsable, aunque
  tenga membresía en el departamento, con cualquier rol.
- **Asignación de roles:** un coordinador de planta puede crear usuarios y asignar **solo** los roles de
  departamento `responsable`, `jefe` y `consulta`. Los roles globales coordinador de planta, `gerencia` y `admin`
  los asigna **solo el admin**. Todo cambio de rol queda en `audit_log` (diff) y **revoca todas las sesiones**
  del usuario afectado (`revoke_all_sessions`, misma transacción).
- **Usuarios** los crean el admin y los coordinadores de planta (decidido, con los límites de roles de arriba).
- **Quién crea acciones e importa (decidido por el cliente, 2026-11-10):**
  - **Crean acciones** el coordinador de planta y el admin (en cualquier departamento; el admin desde el 2026-12-05) y
    el **jefe del departamento del plan** (usuario activo con membresía `jefe`). Responsables, consulta y gerencia no
    crean. Un plan que el actor no ve responde 404; uno visible sin permiso, 403. En un plan
    cerrado no se crean acciones (409). `can_create_action` en `app/domain/permissions.py`.
  - El jefe **solo crea**: al crear fija la fecha límite (explícita o con el atajo +1/+2/+3) y el responsable.
    **Para el jefe el responsable es obligatorio** (sin él, 422 "Indica el responsable de la acción"), porque
    después no podría asignarlo; para el coordinador de planta sigue siendo opcional. Regla:
    `must_assign_responsible_on_create` (quien no puede editar la acción después); la API la entrega en cada plan
    como `responsable_obligatorio` y el formulario marca el campo con ese dato. Después, editar la acción (textos,
    prioridad, responsable) y cambiar la fecha límite con motivo siguen siendo solo del coordinador de planta
    (`can_edit_action` no cambia).
  - **Nadie se asigna una acción a sí mismo, salvo el jefe** (decidido por el cliente, 2026-11-24): al crear una
    acción en un plan de su departamento, el jefe puede elegirse como responsable (`can_self_assign`; un coordinador
    de planta con membresía de jefe, no). Para todos los
    demás (también el coordinador de planta, cuyas acciones gestiona otro) sigue prohibido. La lista de responsables
    posibles la ve quien puede crear acciones en ese plan; incluye al jefe y a nadie más de quien la pide. La regla 2
    no cambia: el jefe-responsable sube la evidencia y la envía a revisión; aprueba un aprobador distinto (§2.2).
  - **Planes e importación:** solo los aprobadores, coordinador de planta y admin (`can_manage_plans`).

### 2.2 Estado (lo registra una persona)

#### 2.2.1 Cumplimiento marcado por el Aprobador, sin evidencias (decidido por el cliente, 2026-11-28; vigente)
La gente de campo no sube archivos: manda la confirmación por correo y el Aprobador la registra. Reemplaza la regla
"completada = evidencia aprobada" mientras `EVIDENCIAS_HABILITADAS=false` (valor por defecto; con `true` vuelve el
flujo con evidencias descrito en el resto de §2.2 y en §2.4, sin «Marcar cumplida» directo).
- **Solo un coordinador de planta o un admin** (desde el 2026-12-05, §2.1) pasa una acción a `completada` con **«Marcar cumplida»** (o llevando el avance
  a 100 %, que abre ese mismo diálogo), desde `pendiente`, `en_progreso` o `en_revision`, **sin pasar por revisión**.
  Queda con avance 100. **Nadie marca cumplida una acción de la que es responsable** (tampoco otro coordinador sobre
  la suya: la marca un coordinador distinto o un admin). Jefe, responsable y gerencia no (403).
- **Fecha de cumplimiento** (`completed_at`): por defecto hoy en la planta; editable, **nunca futura ni anterior al
  inicio del plan** (422). Es la que cuenta para "a tiempo / tarde" (§3) y para la **oportunidad** (§4).
- **Nota «Cómo se verificó»** (`actions.completion_note`): opcional, máx. 500 caracteres; el formulario avisa de no
  escribir datos personales. **La ven solo quienes pueden descargar evidencias** (§2.4: coordinadores de planta,
  gerencia, responsable actual y jefe del departamento, si ven el departamento; también el admin desde el
  2026-12-05); los demás ven la
  fecha de cumplimiento sin la nota. Nunca va en correos ni en logs.
- Fecha, nota, avance 100 y el cambio de estado quedan en el diff de `audit_log` (evento `transition`).
- **Excepción: compromisos de contratistas** (decisión del cliente, 2026-12-08, §11.10). La acción de un compromiso
  se cierra **sola** cuando el revisor del tema acepta el documento en Contratistas: `completada`, avance 100,
  cumplida el día de la aceptación y «Cómo se verificó» = «Verificado en Contratistas», con el revisor como usuario en
  `audit_log`. La verificación es esa aceptación, que ya exige que el revisor no haya enviado ni subido el documento.
- **Avance:** jefes y responsables (con los permisos actuales de `can_update_progress`: el responsable o quien puede
  editar la acción) lo actualizan de **0 a 99 %**; el 100 % solo se registra al marcarla cumplida (`PATCH …/avance`
  con 100 → 422). Con las evidencias encendidas sigue de 0 a 100, como antes.
- **Reabrir** una completada: solo un coordinador de planta o un admin (no la propia), con comentario obligatorio; vuelve a
  `en_progreso`, vacía la fecha de cumplimiento y la nota, y si el avance estaba en 100 lo deja en 99 (con las
  evidencias apagadas el 100 % solo existe en `completada`).
- **Acciones que ya estaban en revisión** al apagar las evidencias: el coordinador las cierra con «Marcar cumplida»
  (fecha por defecto = fecha de envío, o hoy si no la tiene o quedó antes del inicio del plan; sus evidencias
  pendientes quedan aprobadas, con su entrada en `audit_log`) o
  las **devuelve** a `en_progreso` con comentario. No nacen acciones nuevas en revisión (`→ en_revision`: 422).
- Sin avisos de revisión mientras estén apagadas (§5.1). En la interfaz, «En revisión» y «Por revisar»
  desaparecen de filtros, tarjetas, indicadores e inicio cuando no queda ninguna.
- Las demás reglas no cambian: estado ≠ condición, fechas, `due_date` solo con motivo, cancelación con comentario,
  indicadores (`cumplimiento_a_la_fecha` sigue siendo el KPI principal), avisos de plazos y resúmenes semanales.
- Implementado en `app/domain/workflow.py` (`DIRECT_DONE`, `is_mark_done`), `app/domain/completion.py`,
  `permissions.can_view_completion_note` y `actions.transition`; la API ofrece `pide_cumplimiento` en
  `transiciones_disponibles` y `/auth/me` entrega `funciones.evidencias`.

#### 2.2.2 Flujo con evidencias (`EVIDENCIAS_HABILITADAS=true`)
`pendiente → en_progreso → en_revision → completada`, más `cancelada`.
- Pasar a `en_revision` exige al menos una evidencia adjunta.
- Solo un aprobador (coordinador de planta o, desde el 2026-12-05, admin) aprueba (→ `completada`) o rechaza
  (→ `en_progreso`, con comentario).
- Reabrir una completada, cancelar o reactivar una cancelada lo hace un aprobador y exige comentario
  (`APPROVER_ONLY` en `app/domain/workflow.py`; v0.2 se lo había quitado al admin y v0.16 se lo devuelve).
- **Nadie aprueba, rechaza, cancela, reabre ni reactiva su propia acción** (también los coordinadores de
  planta). Propia = el actor es el responsable actual de la acción.
- Además, **no aprueba ni rechaza quien subió cualquier evidencia de la acción** (en cualquier ciclo, incluidas
  las rechazadas), aunque no sea el responsable. Tampoco la **cancela mientras tenga evidencia pendiente**, porque
  cancelar la rechaza (ver abajo); sin evidencia pendiente sí puede cancelarla.
- **No se cambia el responsable de una acción `en_revision`**: primero se rechaza (vuelve a `en_progreso`) y
  luego se reasigna.
- El responsable puede devolver una acción de `en_progreso` a `pendiente`.
- Las transiciones no reservadas (`pendiente ↔ en_progreso`, `→ en_revision`) las hace **solo el responsable
  actual** de la acción (403 a cualquier otro, también a un coordinador de planta). Una acción **sin responsable**
  no avanza (409): primero se asigna.
- **Solo cambian de estado las acciones de un plan activo**: en un plan `borrador` o `cerrado`, 409.
- Toda transición con comentario (obligatorio u opcional, p. ej. al aprobar) lo guarda en `comments` y en el diff
  de `audit_log` (evento `transition`), en la misma transacción.
- Efectos sobre las evidencias (cada cambio con su entrada `evidence`/`review` en `audit_log`): **aprobar** pasa
  las pendientes a `aprobada`; **rechazar** las pasa a `rechazada` con el comentario; **cancelar** (desde cualquier
  estado) las pasa a `rechazada` ("Acción cancelada: " + motivo), así al reactivarla una evidencia vieja no
  cuenta como pendiente.
- **Reactivar o reabrir** revalida al responsable (`can_be_responsible`, leído con bloqueo): una acción cerrada no
  impide desactivar a su responsable ni quitarle la membresía. Si ya no puede serlo, la acción vuelve **sin
  responsable** (`responsible_id` en el diff) y un aprobador la reasigna.
  Implementado en `app/services/actions.py` (`transition`).
- **Las acciones y los planes no se borran** (no hay endpoint DELETE): una acción que ya no aplica se
  **cancela** (con comentario), así el historial y `audit_log` quedan completos.
- El responsable de una acción solo actualiza su **avance** (`progress_pct`, 0–100), que no cambia el estado; el
  resto de campos los edita un aprobador (que no sea el responsable). El jefe que creó una acción no
  la edita ni cambia su fecha (403), ni hace ninguna transición reservada (§2.1).
- Acciones **completadas o canceladas** y cualquier acción de un **plan cerrado** no se editan (409): primero se
  reabre o reactiva la acción, o se reabre el plan.
- **Qué ofrece la interfaz:** la API devuelve en cada acción `transiciones_disponibles` (con
  `comentario_obligatorio`), `editable`, `avance_editable` y `responsable_editable`, calculados con las mismas reglas
  (`available_targets` en `app/domain/workflow.py` llama a `check_transition`; `actions.capabilities`). La UI solo
  oculta; cada cambio se vuelve a validar en el servicio. "Por revisar" (inicio del coordinador de planta) son las
  acciones en revisión de planes activos que el actor puede aprobar: nunca las propias ni aquellas con evidencia
  suya. "Mis acciones" son las abiertas de las que es responsable, en planes activos.

### 2.3 Estado del plan
- **Fecha de finalización (`end_date`, API `fecha_fin`, fase 8):** obligatoria en todo plan nuevo (formulario e
  importador), editable por quien gestiona planes (con diff en `audit_log`); se cambia pero no se vacía y no puede
  ser anterior a la fecha de inicio. Los planes anteriores a la fase 8 pueden seguir sin ella. Es la meta del conteo
  regresivo de los tableros (§4). Una acción con fecha límite posterior se **puede guardar**: la API la marca
  (`pasa_fin_plan`) y el formulario y la vista previa del importador lo advierten.
`borrador → activo → cerrado`, y `cerrado → activo` (reapertura). Nada vuelve a `borrador`; cualquier otro cambio
se rechaza. Lo cambia solo un aprobador, coordinador de planta o admin (`app/domain/plans.py`, `app/services/plans.py`).
- **Cerrar** exige que todas sus acciones estén completadas o canceladas; si no, el error (409) las lista.
- **Reabrir** exige motivo, que queda en el diff de `audit_log`; no se reabre un plan de un departamento inactivo.
- El departamento de un plan no cambia después de crearlo.
- La API devuelve en cada plan `transiciones_disponibles` (con `motivo_obligatorio`) para quien gestiona planes;
  cerrar se ofrece aunque haya acciones abiertas: el 409 las lista.

### 2.4 Evidencias (decidido, 2026-11-15)
- **Apagadas por defecto desde el 2026-11-28** (§2.2.1, `EVIDENCIAS_HABILITADAS=false`): la interfaz no muestra
  evidencias ni sus botones; subir y retirar responden 409, listar, descargar y los límites 404. **No se borra nada**
  (código, tablas ni archivos ya subidos): con `true` vuelve todo lo de esta sección. El archivo original del
  importador no es una evidencia y sigue igual.
- **Quién sube:** solo el **responsable actual** de la acción, con el plan **activo** y la acción en `pendiente` o
  `en_progreso`. Nadie más (ni un coordinador de planta ni el jefe sobre una acción ajena). En `en_revision`,
  `completada` o `cancelada` no se sube. Subir no cambia el estado: después el responsable la **envía a revisión**
  (exige al menos una evidencia pendiente, §2.2).
- **Tipos permitidos:** PDF, JPG/JPEG, PNG, Word `.docx` y Excel `.xlsx`. No se aceptan `.doc`/`.xls` antiguos,
  archivos con macros (`.docm`/`.xlsm` o cualquier OOXML con `vbaProject.bin`), plantillas, ZIP, HTML, SVG, HEIC ni
  ejecutables. Los Office **protegidos con contraseña** tampoco (el archivo cifrado no es un OOXML legible).
  **Confirmado por el cliente (2026-11-16):** usarán fotos del teléfono, Word y Excel; la lista no cambia. HEIC,
  `.doc`/`.xls` y Office con contraseña siguen rechazados: queda como verificación del piloto con teléfonos reales.
  El tipo se decide por el **contenido** (firma del archivo; en OOXML, su estructura interna), nunca por la
  extensión ni por el Content-Type del navegador. Desde el celular, la cámara entrega JPEG.
- **Contenido activo (decidido, 2026-11-15):** un Word o Excel con macros, **objetos OLE incrustados** (pueden
  llevar un ejecutable) o **controles ActiveX**, o que incruste otro documento con macros (p. ej. un `.xlsm`), se
  rechaza **como evidencia** con el mensaje "… guárdalo como PDF y súbelo de nuevo". **No** son contenido activo y se
  aceptan: un Word con un gráfico (su hoja de datos va incrustada como `.xlsx` en `word/embeddings/`) y un Excel con
  controles de formulario comunes (`xl/ctrlProps`). La regla es **solo para evidencias**: el Excel de un plan en el
  importador (vista previa, confirmación y archivo original) se sigue aceptando con objetos incrustados, controles o
  macros (§9). `detect(..., allow_active_content=True)` en `app/file_types.py` lo usa solo el importador.
- **Tamaño:** máximo 10 MB por archivo (`EVIDENCE_MAX_MB`); un archivo vacío se rechaza; máximo **10 evidencias
  pendientes** por acción. El mismo archivo (mismo `sha256`) ya pendiente en la acción se rechaza (409 "Este archivo
  ya está adjunto a la acción"): un reintento con mala señal no duplica copias.
- **Quién descarga** (y ve el nombre del archivo, quién la subió y el comentario de revisión): coordinadores de
  planta, **admin** (desde el 2026-12-05), **gerencia** (decidido por el cliente, 2026-11-16), el responsable actual de la acción, quien la subió y el
  jefe del departamento, **siempre que vean el departamento** (quien perdió la membresía ya no). Cada descarga queda
  en `audit_log`. Los demás que ven el plan (consulta, otros miembros) ven cuántas evidencias hay, su fecha y su estado, pero **no** el
  nombre, quién la subió, el comentario de revisión ni el archivo (mínimo necesario: puede haber datos de salud o
  maternidad). `can_download_evidence` en `app/domain/permissions.py`.
- **Retirar:** quien la subió retira una evidencia `pendiente` mientras la acción siga en `pendiente` o
  `en_progreso` (antes de enviarla a revisión) y vea el departamento. Se borra la fila y el archivo, y queda en
  `audit_log`. Una evidencia ya revisada (aprobada o rechazada) **no se borra nunca**. `can_withdraw_evidence`.
- **Auditoría:** subir, retirar, revisar y **cada descarga** (también las de gerencia) quedan en `audit_log` (quién,
  cuándo, id). El diff lleva id, acción, tipo, tamaño y `sha256`; **nunca** el nombre del archivo (puede traer datos
  personales), que tampoco va a los logs.
- **Almacenamiento:** nombre en disco = UUID sin extensión bajo `STORAGE_DIR` (carpeta 0700, archivos 0600); nunca
  se usa nada que venga del cliente para armar la ruta. Se escribe primero el archivo y luego la fila: si la
  transacción falla se borra el archivo, así nunca queda una fila sin archivo. El nombre original se guarda saneado
  (sin ruta ni caracteres de control, máx. 255) solo para mostrarlo a quien puede descargar. Descarga solo por
  endpoint autorizado (`attachment`, `nosniff`, `no-store`).
- **Conservación (decidido por el cliente, 2026-11-16):** las evidencias y los archivos originales del importador
  **no se borran nunca**: sin plazo ni borrado automático. La única excepción sigue siendo **Retirar** una evidencia
  pendiente que aún no se envió a revisión (arriba). Consecuencia para el despliegue (fase 9): el almacenamiento solo
  crece; hay que dimensionar el disco y los respaldos.

## 3. Condición (la calcula el sistema, no se guarda)
| Condición | Regla |
|---|---|
| `cancelada` | estado cancelada |
| `cumplida` | completada y `completed_at` ≤ `due_date`, o importada sin fecha (esta última no suma en "oportunidad") |
| `cumplida_tarde` | completada y `completed_at` > `due_date` |
| `en_revision` | en revisión enviada a tiempo; si se envió tarde y ya venció → `vencida` |
| `vencida` | no cerrada y hoy > `due_date` |
| `por_vencer` | no cerrada y faltan ≤ N días (N = días de aviso del departamento del plan; ver abajo) |
| `al_dia` | resto |

`completed_at` = **fecha de cumplimiento** que indica el aprobador al marcarla cumplida (§2.2.1, por defecto hoy).
Con las evidencias encendidas: fecha de envío de la evidencia que fue aprobada (la demora del revisor no penaliza) ❓.
- Enviar a revisión fija `submitted_at` = hoy en la planta. Aprobar fija `completed_at` = `submitted_at`.
  Rechazar y cancelar en revisión vacían `submitted_at`; reabrir vacía `submitted_at` y `completed_at`; cancelar
  (fuera de revisión) y reactivar no tocan fechas.
- **Revisado en la fase 4:** el importador no crea acciones en `en_revision` (ningún estado del Excel se traduce a
  él: §9). La regla queda como respaldo: una acción en `en_revision` sin `submitted_at` se aprueba con
  `completed_at` = hoy (fecha de la aprobación).

**Umbral de "por vencer" (decidido, 2026-11-11).** N = `departments.warn_days` del departamento del plan
("Días de aviso", lo ajusta el admin en la pantalla de Departamentos). Un departamento nuevo nace con **15**
(`DEFAULT_WARN_DAYS` en `app/domain/condition.py`; la API lo aplica si el formulario no envía el campo). El aviso a
**3 días** es solo un aviso adicional (§5): no cambia la condición. Una acción que vence hoy está
`por_vencer`, no `vencida`.

**La condición nunca se guarda** (regla 1 de `CLAUDE.md`): la API la calcula en cada respuesta con
`compute_condition`, hoy = `plant_today()` (dependencia `plant_today_dep` de `app/deps.py`, que los tests fijan) y el
umbral del departamento. Cada acción trae `condicion`, `dias_restantes` (negativo = días de atraso; `null` si está
cerrada) y `avance_esperado` (lineal entre inicio y vencimiento, la columna K del Excel; `null` si está cerrada).

**Fechas vs. marcas de tiempo.** Plazos y fechas de negocio (`due_date`, `completed_at`…) son `DATE` en la zona de
la planta (`PLANT_TZ`); "hoy" = `plant_today()`. Las marcas de tiempo técnicas (`created_at`, `updated_at`,
`audit_log.at`, `uploaded_at`…) se guardan en **UTC** (en código: `utcnow()`, nunca `datetime.now()` sin zona) y se convierten a `PLANT_TZ`
solo para mostrar.

## 4. Indicadores
- **Cumplimiento a la fecha** (único KPI principal; **decidido por el cliente, 2026-11-29**) = completadas / total
  sin canceladas. Es lo que antes se llamaba "avance del plan": desaparecen ese nombre y la base de "exigibles"
  (vencimiento ≤ hoy), que dejaba en "Sin exigibles" un plan sin acciones vencidas (Infraestructura: 12 completadas
  de 166 sin ninguna vencida = 7 %). El mismo cálculo en API (`Compliance.cumplimiento_a_la_fecha`), web (inicio,
  tableros, tabla por departamento, cabecera del plan y Gestión de actividades) y resúmenes por correo.
- **Oportunidad** = completadas a tiempo / completadas (sin cambios).
- Los planes del departamento de **compromisos de contratistas** (tipo `contratistas`, §11.10) **no cuentan** en
  indicadores, tableros de alcance (`/tablero` sin departamento), inicio ni resúmenes semanales (decisión del
  cliente, 2026-12-08). El tablero del propio plan sí funciona.
- Canceladas se excluyen de todo.
- **Completada tarde (decidido, 2026-11-11):** cuenta como cumplida en cumplimiento a la fecha y **no** en
  oportunidad. Una completada importada sin fecha de cierre tampoco suma en oportunidad.
- Sin base (denominador 0) el indicador es `null`, nunca 0 %. Cumplimiento a la fecha sin acciones: la interfaz y
  los correos muestran "—", sin texto de apoyo (oportunidad conserva el suyo).
- **Alcance (decidido):** cada plan trae sus indicadores (`compute_compliance` con el umbral de su departamento).
  Los de un **departamento** se calculan con las acciones de sus planes **activos** (ni borrador ni cerrados).
  `GET /api/v1/indicadores` devuelve un bloque por departamento activo que el actor puede ver
  (`can_view_department`) y el **total de planta** solo a quien ve todos los departamentos (coordinador de planta,
  admin y gerencia, `can_view_all_departments`). El total de planta suma los contadores de cada departamento (cada uno
  con su umbral).
- **Avance esperado** = tiempo transcurrido entre inicio y vencimiento (idéntico a la columna K del Excel).

### 4.1 Tableros (fase 8, decidido por el cliente 2026-11-25: para todos los departamentos)
Solo lectura, calculados en el servidor en cada respuesta con "hoy" de la planta (`app/domain/dashboard.py`,
`app/services/dashboards.py`); nada se guarda y no dejan `audit_log` (la única excepción son las fotos diarias de la
evolución, §4.2, que escribe el job, nunca una consulta).

**Ajustes del cliente (v0.14, 2026-11-29; prevalecen sobre lo que digan los puntos de abajo):**
- **Tarjetas:** donde aparecen juntas, primero «N.º de actividades» (total sin canceladas) y después «Cumplimiento a
  la fecha» (con su barra), en el inicio, los tableros y la cabecera del detalle del plan. Ya no hay tarjeta
  «Avance»/«Avance del plan» ni textos de apoyo («Sin exigibles», «N de M exigibles», «Sin canceladas»). En los
  tableros, «Por estado» no repite el total: Sin empezar, En proceso y Completadas, que suman el N.º de actividades.
- **Cuenta regresiva** (inicio, tableros y tablero del plan): solo los círculos Días · Horas · Minutos · Segundos y
  «Faltan N días · dd/mm/aaaa» (o «Plan finalizado»); sin título, sin nombre del plan y sin la barra «Día X de Y» (la
  API los sigue entregando). Sin fecha meta: en los tableros, «Sin fecha de finalización ni acciones abiertas»; en
  el inicio no se muestra.
- **Filtros por tablero:** «Indicadores – Áreas», solo «Área»; «Indicadores – Infraestructura», Área, Distrito,
  Finca, Categoría y Prioridad; tablero de un plan, Área y, si el departamento es de infraestructura, Distrito,
  Finca, Categoría y Prioridad. **Estado y condición no son listas**: los aplican las tarjetas «Por estado»/«Por
  condición» y los enlaces del inicio, y siempre quedan a la vista como chip «Filtrado por: …» que se quita (o con
  «Quitar todos»), con la tarjeta marcada y la lista de esas acciones. Un enlace con un filtro que el tablero no
  ofrece (p. ej. prioridad en Áreas) no lo aplica: nunca un filtro oculto activo. La lista de acciones del plan
  (filtro «Condición») y el Calendario no cambian. La API conserva todos los filtros.
- **Áreas:** sin «Avance por prioridad» (tampoco en el tablero de un plan de áreas). En su lugar, «Avance por
  departamento» (% completadas sobre el total sin canceladas, como distrito y finca; orden por %, empate: más
  acciones, nombre), con las filas por departamento que ya entrega la API (respetan los filtros; sin departamentos
  sin acciones). Clic en un departamento = filtro «Área» con ese departamento. El gráfico «Por departamento:
  completadas y sin completar» (barras apiladas) lo quitó el cliente el 2026-12-05.

**Ajustes del cliente (fase 11, 2026-12-13; prevalecen sobre lo de abajo):**
- **Fila superior sin huecos:** en el tablero del plan, Áreas e Infraestructura, la cuenta regresiva va a la
  izquierda y «N.º de actividades» y «Cumplimiento a la fecha» apiladas a la derecha, estiradas a la misma altura (el
  contenido de cada tarjeta, centrado). En el celular, la cuenta regresiva a todo el ancho y las dos tarjetas lado a
  lado debajo. Se comprueba con Playwright a 1280, 1440, 1920 y 390 px (`e2e/tests/dashboard-layout.spec.ts`).
- **Cuenta regresiva «flip»** (`components/CountdownFlip.tsx`, el mismo en el inicio y los tableros): casillas
  grandes DÍAS · HORAS · MINUTOS · SEGUNDOS en el azul de la marca (#001A71) con números blancos, en rojo cuando es
  urgente (como antes). La casilla que cambia voltea, sin animación con `prefers-reduced-motion`. Conserva «Faltan N
  días · fecha» y sigue **sin** nombre del plan (v0.14). El tic de 1 s vive solo en ese componente.
- **«Avance por departamento» en velocímetros** (Áreas): uno por departamento, semicírculo con bandas de color y
  aguja en el % de completadas (completadas / total sin canceladas); debajo, el nombre, el % en un recuadro azul de
  la marca y «N de M». **Cortes:** rojo < 50 %, amarillo 50–79 %, verde ≥ 80 % (`GAUGE_BANDS` en `src/gauge.ts`, una
  sola constante; la banda se decide sobre el % entero que se muestra: un «80 %» siempre va en verde). Son colores con
  significado, explícitos (rojo 7, amarillo 6, verde 7 de Mantine), nunca la marca;
  el % y «N de M» siempre van escritos (el color nunca es la única señal). Sin acciones: «—» y sin aguja. Clic =
  filtro «Área» como antes; «Ver como tabla» con departamento, avance, completadas y total; 2 por fila en el
  celular; la aguja entra con una animación corta (sin ella con reduced-motion).

**Rediseño (decidido por el cliente, 2026-11-29):**
- **Dos tableros por tipo de departamento:** «Indicadores – Áreas» (RH, SSO, RSE, Agronomía…: sin filtros ni
  gráficas de distrito, finca y categoría) e «Indicadores – Infraestructura» (con ellos). El tipo es un atributo del
  departamento (`departments.kind`, API `tipo`: `areas` o `infraestructura`, por defecto `areas`) que **solo el admin**
  cambia en Departamentos (con diff en `audit_log`); nunca se deduce de nombres ni códigos. `GET /api/v1/tablero?tipo=`
  reduce el alcance a los departamentos de ese tipo (sin `tipo`, todo lo visible). `/auth/me` entrega
  `permisos.ver_tablero_areas` / `ver_tablero_infraestructura` (ve algún departamento activo de ese tipo) para el menú
  y los accesos del inicio. El tablero de un plan oculta distrito, finca y categoría si su departamento es de áreas.
- **Tarjetas «Por condición»:** Vencida, Por vencer y **Cumplida = todas las completadas** (cumplida + cumplida
  tarde; al pulsarla filtra por estado completada). Cancelada solo si hay. Sin «Al día», «Cumplida tarde» ni «En
  revisión». El % sigue siendo sobre el total sin canceladas. Los chips de cada acción siguen distinguiendo «Cumplida»
  y «Cumplida tarde», y la **oportunidad** no cambia.
- **Filtro «en proceso»** (`estado=en_proceso`): en progreso o en revisión. Lo usan la tarjeta «En proceso» del inicio
  y la del tablero (desde v0.14 la web no tiene lista de estado; la API acepta el filtro). En toda la interfaz el estado `en_progreso` se llama **«En proceso»**, como lo
  llama el cliente (el código y la API no cambian).
- **Tarjetas «Por estado»:** Sin empezar + En proceso + Completadas = N.º de actividades (v0.14: sin tarjeta Total,
  el N.º va arriba).
- **Lista de acciones del plan** (escritorio y celular): cada fila muestra solo la acción principal («Marcar cumplida»
  o «Reabrir»); «Cancelar acción» y las demás transiciones van a un menú «⋯» de la fila, con la misma confirmación y
  comentario, y siguen todas en el detalle. El menú sale de `transiciones_disponibles` (sin permisos nuevos).
- **Cuenta regresiva:** hasta las **23:59:59 de la fecha meta en la zona de la planta**. La API entrega `fin` (ese
  instante en UTC) y el `plan` de esa fecha (empate: el de menor id); el navegador solo resta instantes, nunca usa su
  zona horaria. Círculos Días · Horas · Minutos · Segundos (rojo si es urgente) y «Plan finalizado» al pasar (sin
  negativos). También en el inicio. Desde v0.14, sin título, sin nombre del plan y sin la barra «Día X de Y».
- **Inicio:** tarjetas de entrada del alcance de cada usuario (N.º de actividades sin canceladas, completadas, en
  proceso, sin empezar y atrasadas = condición vencida), una fila por tipo de tablero que ve, cada una enlazada a su
  tablero con el filtro; cumplimiento a la fecha como KPI principal. Sin semáforo por departamento.
  **Fase 11 (ref. 02 del cliente), sin quitar nada de lo anterior:** encabezado con «Bienvenido», chip del rol
  (global, o el rol de departamento más alto con sus códigos) y la fecha de la planta, junto a la cuenta regresiva;
  cuatro tarjetas del alcance de la persona: «Cumplimiento a la fecha» (con la diferencia en puntos de la semana en
  curso frente a la anterior, las mismas semanas de §4.2), «Acciones vencidas», «Por vencer» y, para quien recibe el
  aviso `contratistas_por_revisar`, «Documentos por revisar» (§11.8; si no, «Completadas»; el admin, que no recibe
  avisos, ve «Completadas»). Con un solo tipo de tablero
  visible, cada tarjeta enlaza a ese tablero con su filtro; con los dos, sin enlace (lo hacen las filas por tablero).
  «Documentos por revisar» enlaza siempre a la bandeja `/contratistas/revisar`. Debajo de los accesos rápidos, dos
  paneles: «Documentos por revisar» (los 5 más antiguos, sin archivos ni textos, y la bandeja) o «Mis acciones
  abiertas», y «Próximos vencimientos (7 días)» con «#N · Departamento» y el plan debajo. Quien revisa contratistas
  no pierde «Mis acciones abiertas»: va al final, con la misma condición de antes. Menú lateral con íconos, avatar con
  iniciales (sin fotos) y esqueletos de carga.
- **Por plan** (`GET /api/v1/plans/{id}/tablero`, quien ve el plan): totales por estado y por condición, indicadores
  (cumplimiento a la fecha = completadas / total y oportunidad), conteo regresivo, desgloses por prioridad, categoría, distrito, finca y área
  (cantidad, completadas y % de avance; canceladas fuera) y la **curva semanal** acumulada de cumplidas frente a
  planeadas.
- **Por departamento y de planta** (`GET /api/v1/tablero[?departamento_id=][&areas=…]`): lo mismo con las acciones
  de los planes **activos**, más una fila por departamento. **Cambio de la fase 8b (2026-11-26):** sin
  `departamento_id` el alcance es **todo lo que el actor ve**: la planta para quien ve todos los departamentos
  (coordinador de planta, admin y gerencia, `alcance: "planta"`); para los demás, la suma de sus departamentos activos
  (`alcance: "departamentos"`, nunca se rotula "planta"); sin ningún departamento visible, 403. El total de planta de `/indicadores` (§4) no cambia. Con `departamento_id`, ese departamento (404 si no lo
  ve). Incluye la lista de acciones del grupo filtrado (máx. 50, por fecha límite) para la lista al hacer clic.
- **Filtros:** distrito, finca, categoría, área (en el plan), prioridad, **estado** y condición; se aplican después
  de la visibilidad (nunca la amplían). En la web, desde v0.14, cada tablero muestra solo algunos como lista (arriba)
  y estado y condición solo por tarjetas, con chip visible. Las opciones de cada filtro salen de lo que el actor ve, antes de filtrar.
- **Filtro "Área" (fase 8b) de planta y departamentos:** selección múltiple que lista **cada departamento visible**
  y, dentro de él, sus áreas (de sus planes activos), p. ej. "Infraestructura · Ingeniería". Cada opción es un
  departamento entero (`areas=5`) o un área de un departamento (`areas=5:Ingeniería`); varias se suman (unión). Sin
  selección = todo lo visible: el tablero abre siempre con la información completa y el filtro solo reduce. Pedir
  un departamento que el actor no ve, aunque sea dentro del filtro, es 404; un área que no existe no trae nada.
  Con el filtro, la tabla por departamento, el conteo regresivo y el eje de la curva semanal se limitan a los
  departamentos elegidos (días de aviso del departamento si es uno solo; si no, 15). Los departamentos inactivos no
  aparecen nunca. En la web reemplaza al antiguo selector "Tablero de".
- **Desgloses solo donde aplica (fase 8b):** distrito, finca, categoría y área **omiten las acciones sin dato** (nunca
  una barra "Sin dato" por un departamento que no usa el campo) y la web solo muestra el gráfico si hay algún grupo.
  Distrito y finca se ordenan por **% de avance** (completadas / total sin canceladas) de mayor a menor (empate: más
  acciones, luego nombre), con el % en la barra (fuera del relleno si no cabe) y el conteo al lado; los nombres
  largos hacen salto de línea, nunca se cortan. Categoría y área, por cantidad. El título del tablero de Indicadores
  es el nombre del departamento si el alcance tiene uno solo, y el filtro "Área" se oculta si ese único
  departamento no tiene áreas.
- **Conteo regresivo:** días hasta la fecha de finalización del plan (§2.3); si el plan no la tiene, hasta la fecha
  límite más lejana de sus acciones abiertas. En departamento y planta, la fecha de finalización **más próxima** de
  los planes activos que **aún no pasó** (si todas pasaron, la más reciente: muestra los días de atraso). Es
  **urgente** (la web lo muestra en rojo, siempre con el número) cuando faltan ≤ días de aviso del departamento (§3;
  en la planta, 15).
- **Día X de Y (tiempo transcurrido; la API lo sigue entregando, la web no lo muestra desde v0.14):** junto al conteo, "Día X de Y" del plan cuya fecha meta se muestra: Y = días
  del inicio del plan a la meta (ambos incluidos), X = días desde el inicio hasta hoy contando el inicio como día 1
  (0 antes de empezar; nunca más que Y), con una barra de X / Y. Lo calcula el servidor con "hoy" inyectado
  (`dashboard.countdown`); sin inicio válido (posterior a la meta) no se muestra.
- **Tarjetas (fase 8b, en lugar de la dona; histórico: lo vigente es el rediseño y v0.14 de arriba):** dos filas con título. **"Por estado":** Total (sin canceladas), Sin
  empezar (`pendiente`) y En progreso; clic = filtro por estado (en Total, lo quita). **"Por condición":** vencidas,
  por vencer, al día, en revisión, cumplidas y cumplidas tarde (también en 0), más canceladas solo si hay; cada una
  con número, % sobre el total sin canceladas (canceladas: "fuera del total", sin %) y el color de su etiqueta de
  condición (`CONDITION_COLOR`, nunca como única señal); clic = filtro por condición. En revisión y completadas no van
  en la fila de estado para que ningún número se repita en pantalla. Aparte: cumplimiento a la fecha, avance y el
  conteo regresivo. En el teléfono, dos tarjetas por fila.
- **Curva semanal** (semanas ISO, lunes a domingo, desde el inicio del plan hasta la fecha meta; máx. 104 semanas,
  siempre con la de hoy): **planeadas** acumuladas por `original_due_date` (línea base fija: una reprogramación se
  ve como atraso, decidido 2026-11-25) y **cumplidas** acumuladas por `completed_at` (las completadas importadas sin
  fecha de cierre cuentan desde la primera semana). Las semanas futuras no tienen cumplidas.

### 4.2 Evolución del cumplimiento (decidido por el cliente, 2026-12-05)
**Fase 11 (2026-12-13), prevalece sobre la presentación de abajo:** la web lo muestra como **«Cumplimiento semana a
semana»**: una barra por semana (lunes a domingo, fechas de la planta) con **una sola variable**, el cumplimiento a
la fecha al cierre de cada semana (su último día con base; un día sin acciones no la borra). La semana en curso
usa el valor de hoy y se marca «en
curso» (verde más claro). Cada barra lleva su %; el tooltip, la semana y la diferencia en puntos con la anterior (sin
diferencia en la primera, si falta la anterior o si alguna no tiene base). El gráfico muestra las últimas 26
semanas; «Ver como tabla» las lista todas. La web ya no muestra «Esperado» ni «Avance promedio reportado»; la API no
cambia (sigue entregando la serie diaria con las tres series) y la agrupación vive en `weeklyBars`
(`src/evolution.ts`). «Cumplidas frente a planeadas, por semana» no cambia.

"El día 10 íbamos en 20 %, al otro día en 22 %…": gráfico de líneas «Evolución del cumplimiento» en «Indicadores –
Áreas», «Indicadores – Infraestructura» y el tablero de cada plan (`app/domain/progress_history.py`,
`app/services/progress_history.py`; `GET /api/v1/plans/{id}/tablero/evolucion` y `GET /api/v1/tablero/evolucion`,
solo lectura, sin `audit_log`).
- **Series por día** (sobre las acciones que existían ese día; canceladas fuera según su estado de ese día):
  - **Cumplimiento a la fecha** = completadas / total sin canceladas (el mismo KPI de §4; sin acciones, `null`).
  - **Avance promedio reportado** = promedio del % de avance (`real_progress`: completada = 100 %, abierta 0–99 %, sin
    dato = 0 %).
  - **Esperado** = promedio del avance esperado (§4, columna K) con las fechas de inicio y límite **de ese día**, de
    todas las no canceladas (también las completadas: es la curva del cronograma). Una reprogramación lo cambia desde
    el día en que se hizo.
- **Hoy en vivo**: el último punto se calcula con las acciones actuales; los anteriores salen de las fotos. Tooltip:
  fecha, «Día N del plan» (el inicio es el día 1; en Áreas e Infraestructura, el inicio más temprano de los planes
  elegidos) y los tres %. Sin días anteriores, el gráfico lo dice («La evolución empieza hoy…»). Hasta 730 días.
- **Filtros (ajuste del cliente):** solo los de datos del tablero (departamento/«Área», distrito, finca, categoría,
  prioridad), sobre las acciones que hoy cumplen el filtro. **Estado y condición no se aplican** (con «Completadas»
  la línea subiría a 100 %); si hay uno activo, el gráfico lo dice. Misma visibilidad que el tablero: el plan con
  `plans.get` (404 si no se ve); Áreas/Infraestructura, planes activos.
- **Fotos diarias** (`action_snapshots`): una fila por acción y día de la planta con estado, % de avance, fecha de
  inicio y fecha límite. Nunca la condición (regla 1) ni textos. La foto del día D es el estado **al cierre de D**
  (23:59:59 de la planta): el actual "rebobinado" con los cambios de `audit_log` posteriores, así que es exacta aunque
  el job corra después de medianoche y rellena los días que el cron se haya saltado.
- **Job** (§5.4): cada ejecución toma las fotos de los días pendientes hasta ayer (marcador `snapshot_runs.snapshot_for`,
  único, en la misma transacción que las filas). Sin días pendientes no carga nada más (corre cada 15 minutos).
- **Días anteriores al despliegue (reconstrucción):** la primera ejecución empieza en la creación (`create`/`import`)
  más antigua. Es seguro porque todo cambio de estado, avance y fechas deja `audit_log` con `[antes, después]`; aun
  así se comprueba **por plan**: la historia de cada acción, reproducida desde su creación, debe coincidir en cada
  "antes" y terminar en la fila actual. Un plan que no lo cumple (alguien cambió una fila sin pasar por un servicio)
  no se reconstruye: su evolución empieza en la foto de ayer y la entrada de `audit_log` lo lista. Si una acción del
  tablero no tiene fotos desde su creación, la serie empieza en su primera foto (todos los puntos con el mismo
  conjunto) y el gráfico lo avisa.

## 5. Avisos por correo y en la app (decidido, 2026-11-19, fase 7)
Todo aviso aparece en la **campana** de la app y además sale por **correo**. Nunca se avisa a quien hizo el cambio,
ni a usuarios inactivos, sin correo o con la invitación sin aceptar (`can_receive` en `app/domain/alerts.py`).

### 5.1 Qué se avisa
1. **Plazos, al responsable** (job, una vez por día de la planta desde `ALERTS_TIME`, 06:30 hora de la planta). Solo
   acciones `pendiente` o `en_progreso` de planes **activos** con responsable (`deadline_notice`):
   - **por vencer**: al entrar en los días de aviso del departamento (§3);
   - **faltan 3 días**: aviso adicional mientras falten 1–3 días (con los días reales); no cambia la condición;
   - **vence hoy**;
   - **vencida**: una vez por fecha límite, y un **recordatorio por semana ISO** mientras siga vencida (en la
     primera generación de la semana, normalmente el lunes; nunca en la misma semana del primer aviso).
   - Se envía **solo el aviso más urgente** que aplique hoy: si el job no corrió algún día, o la acción nace ya
     dentro de la ventana, los anteriores no se envían después. Con días de aviso ≤ 3, "faltan 3 días" puede ganarle a
     "por vencer" (este no sale); con 0, el primero es "vence hoy".
   - La clave de deduplicación incluye la **fecha límite**: si cambia, los avisos vuelven a aplicar con la nueva.
     Cambiar los días de aviso no repite un aviso ya creado.
2. **Eventos**: en la app al instante (dentro de la transacción del cambio); el correo, en el siguiente envío.
   - **asignada**: al responsable nuevo, al crear o reasignar en un plan activo. Cuando un plan pasa de borrador a
     activo (o se importa ya activo), cada responsable recibe **un solo aviso** con sus acciones. Un plan en borrador
     no avisa.
   - **fecha límite cambiada**: al responsable.
   - **fechas límite reprogramadas** (reprogramar en bloque, §1.1; 2026-12-05): un solo aviso por responsable con
     cuántas de sus acciones se movieron y la fecha nueva (sin el motivo ni textos). Antes de enviar se descarta si
     ninguna sigue a su cargo, abierta y con esa fecha.
   - **por revisar**: a los coordinadores de planta activos que pueden aprobarla (`workflow.available_targets`, igual
     que "Por revisar" del inicio): nunca al responsable ni a quien subió una evidencia de esa acción. **El admin no
     recibe avisos ni resúmenes** aunque actúe como Aprobador (2026-12-05, §2.1).
   - **rechazada** y **aprobada**: al responsable (sin el comentario de revisión).
   - Con las evidencias apagadas (§2.2.1) no se generan **por revisar**, **rechazada** ni **aprobada**, y el job
     descarta las que quedaran pendientes de envío; marcar cumplida no avisa. Las ya creadas siguen en la campana.
3. **Resúmenes semanales** (primera generación diaria de la semana ISO, normalmente el lunes), solo si hay acciones
   abiertas en planes activos:
   - al **jefe** de cada departamento, de su departamento: cumplimiento a la fecha, vencidas y por vencer en lista
     (N.º, plan, fecha límite y responsable) y cuántas están en revisión;
   - a los **coordinadores de planta y a gerencia** (nunca al admin): un solo resumen **consolidado** de la planta (una fila por departamento y el
     total), con `app/services/indicators.py` (solo planes activos).
   - Implementado con la propuesta por defecto; **pendiente de que el cliente lo confirme** (`plan-trabajo.md`).
4. **Contratistas** (§11.8): documentos por revisar (job), documento rechazado (evento) y, desde la etapa 2
   (2026-12-08), vencimientos de contratos y documentos a los gestores (job): `contrato_por_vencer`,
   `contrato_vence_hoy` y `documento_por_vencer`.

### 5.2 Antes de enviar (descarte)
El job vuelve a comprobar cada aviso; si ya no aplica se marca `descartado` (no sale por correo, sigue en la campana):
- el destinatario ya no puede recibir (§5) o ya no ve la acción (la misma regla que el detalle: `plans.can_view`);
- **asignada, fecha límite cambiada y plazos**: el destinatario ya no es el responsable, la acción se cerró
  (completada o cancelada) o el plan ya no está activo; los de plazos, además, si cambió la fecha límite o la acción
  pasó a revisión;
- **por revisar**: la acción ya no está en revisión o el aprobador ya no puede aprobarla;
- **aprobada y rechazada** se envían siempre (informan del resultado) si el destinatario sigue siendo válido;
- resúmenes: el destinatario ya no es jefe de ese departamento, o ya no es aprobador ni gerencia.

### 5.3 Correo
- **Un solo correo por persona y envío**, agrupando todo lo nuevo. **Tope diario** configurable
  (`ALERTS_DAILY_CAP`, 400 por defecto; Gmail personal permite 500): al alcanzarlo, lo demás queda pendiente para el
  día siguiente y el job lo informa.
- **Listas largas (fase 8):** cada lista de un correo (avisos de acciones, vencidas y por vencer de un resumen)
  muestra como máximo **20** acciones y luego "y N más en la plataforma" (`MAX_LISTED` en `app/mail_templates.py`);
  el total se sigue mostrando.
- **Contenido mínimo**: nunca el texto de la acción, del hallazgo, de la evidencia ni de los comentarios (pueden
  traer datos de salud o maternidad). Sí: departamento, título del plan, N.º, fecha límite (dd/mm/aaaa), condición y
  el enlace `PUBLIC_URL/planes/:id?accion=:id`. Texto plano y HTML simple en español; todo dato de usuario escapado
  en el HTML; asunto fijo sin datos de usuario; cabecera `Auto-Submitted: auto-generated`; sin imágenes remotas ni
  rastreo.
- **Envío** con `smtplib` (`app/mailer.py`). Configuración `SMTP_*`, `MAIL_FROM`, `ALERTS_TIME`,
  `ALERTS_DAILY_CAP`, `ALERTS_MAX_ATTEMPTS`; por defecto Mailpit (localhost:1025). Con `ENV=production` son
  obligatorios, y sin TLS solo se permite un servidor local.
- **Nunca un correo real por accidente**: con `ENV` distinto de production el job solo envía a un servidor local
  (localhost, 127.0.0.0/8, ::1); con cualquier otro se niega. `make mail-test TO=…` envía un correo de prueba sin
  datos de la plataforma; en desarrollo acepta un servidor externo solo con `EXTERNO=1` (`--servidor-externo`).
- **Secretos y logs**: la contraseña SMTP nunca va en logs, errores, `audit_log` ni respuestas. Los logs del job
  solo llevan ids y conteos (nunca direcciones, nombres ni textos). De un error SMTP se guarda solo el código
  (numérico o extendido, p. ej. `5.4.5`), nunca el texto del servidor.

### 5.4 Job (`python -m app.cli.alerts`, `make alerts`; cron cada 15 min, proceso aparte de uvicorn)
- Genera los avisos de plazos y los resúmenes **una vez por día de la planta** (marcador `alert_runs.generated_for`,
  escrito en la **misma transacción** que los avisos: si la generación falla a medias, no queda marcado y la
  siguiente ejecución la reintenta) y en **cada** ejecución envía los correos pendientes.
- **Idempotencia**: `notifications.dedupe_key` única por destinatario, tipo, acción y lo que corresponda (fecha
  límite, semana ISO, entrada de `audit_log` del evento). Una sola ejecución a la vez (`GET_LOCK` de MySQL); aun
  así, la clave única impide duplicados si dos coinciden.
- **Envío**: se reclaman los pendientes (`enviando`) antes de enviar y se marcan `enviado` después. Un `enviando`
  que quedó de un proceso caído pasa a `sin_confirmar` y **no se reenvía** (el aviso sigue en la campana).
- **Errores** (`mailer.classify`):
  - de un correo, temporal (4xx al enviarlo) → se reintenta en la siguiente ejecución hasta `ALERTS_MAX_ATTEMPTS`
    (luego `fallido`); permanente del destinatario (5xx) → `fallido`;
  - del **servidor** (no conecta, TLS, tiempo agotado, desconexión, 421) → se detiene esa ejecución **sin gastar
    intentos** y todo sigue pendiente para la siguiente: una caída no marca fallida la cola;
  - de la **cuenta** (autenticación rechazada, **cuota diaria agotada** de Gmail = 550 con `5.4.5`, remitente
    rechazado, función no soportada) → detiene el envío, deja todo pendiente y lo informa (código de salida 1). La
    contraseña de aplicación de Gmail se revoca si cambia la contraseña de la cuenta.
- **Fotos de la evolución (§4.2):** antes de los avisos, en el mismo cerrojo y a cualquier hora (no esperan
  `ALERTS_TIME`), las fotos de los días pendientes hasta ayer. Si fallan, el log lleva solo el tipo de error y los
  avisos siguen.
- Opciones solo de desarrollo (se niegan con `ENV=production`): `--fecha AAAA-MM-DD` (día simulado) e
  `--ignorar-hora`. `--simular` muestra los conteos sin escribir ni enviar.
- Al terminar, una línea: creados, enviados, fallidos, descartados y pendientes.
- **Alerta de correos detenidos** (decisión del cliente, 2026-12-08, tras el fallo del 30/11 que pasó cinco días
  sin que nadie lo notara): el **admin y los Aprobadores** (`permissions.can_view_mail_health`) ven arriba de cada
  pantalla «Los correos no están saliendo desde dd/mm/aaaa hh:mm: N pendientes» si hay avisos con el correo
  `pendiente` creados hace **más de 2 horas** o si la **última ejecución que intentó enviar** (`alert_runs` con
  `finished_at`: envió, falló, descartó o se detuvo) terminó con el envío detenido (`alert_runs.stopped_code`:
  autenticación, cuota o remitente) o **sin enviar ninguno y con alguno fallido** (un 4xx en cada correo los lleva a
  `fallido` en unos 45 min, antes de las 2 h). «Desde»
  es el pendiente más antiguo, en hora de la planta; N, los pendientes. Se calcula al leer
  (`GET /api/v1/estado-correos`, `app/domain/mail_health.py`) con lo que ya guardan `notifications` y `alert_runs`:
  solo una fecha y un conteo, sin datos personales. También salta si el cron no corre o si se alcanza el tope diario
  (en ambos casos los correos de verdad no están saliendo). La web consulta cada 5 min con la pestaña visible. En
  desarrollo, sin `make alerts`, cualquier aviso de más de 2 h deja la alerta a la vista: es lo esperado.

### 5.5 Campana
- `GET /api/v1/notificaciones` (los últimos N, más recientes primero, con el contador de no leídos),
  `GET /api/v1/notificaciones/no-leidas`, marcar uno o todos como leídos. Cada usuario solo ve y marca los suyos
  (los de otro → 404).
- La campana **sí** muestra el texto de la acción, calculado al leer y solo si el usuario todavía la ve (misma regla
  que el detalle); si no, "Acción no disponible". La web consulta cada 60 s solo con la pestaña visible.

### 5.6 `audit_log` (excepción acotada a la regla 4)
- Los avisos de eventos nacen **dentro de la transacción del cambio**, que ya se audita.
- El job no deja rastro si no hizo nada. La **generación diaria** con avisos deja su entrada (`alert_run`/
  `generate`: día y creados) **en la misma transacción** que los avisos; el **envío** deja una entrada por ejecución
  (`alert_run`/`run`, sin usuario, con los conteos y sin destinatarios) si envió, falló, descartó o se detuvo, aunque
  el envío termine con un error inesperado.
- Las **fotos de la evolución** (§4.2) dejan una entrada por ejecución que escribió algo (`snapshot_run`/`run`, sin
  usuario, en la misma transacción que las fotos): desde, hasta, días, filas, planes reconstruidos y los ids de los
  que no se pudieron reconstruir.
- El detalle de cada aviso (destinatario, tipo, estado del correo, intentos, último código) queda en
  `notifications`. **Única excepción** a la regla 4: el estado de envío y de lectura de `notifications` no se
  audita; su rastro es la propia tabla.
- **Pendiente (fase 9):** purgar avisos antiguos.

## 6. Plazos RSPO (referencia para `finding_type`) ❓ confirmar con el organismo certificador
- NC mayor en auditoría anual/recertificación: 90 días.
- NC menor: hasta la siguiente auditoría (máx. 12 meses); si no se cierra, pasa a mayor.
- La P&C 2024 es obligatoria desde el 31-may-2026; los Excel citan numeración 2018 (6.2.2). Guardar la versión.

## 7. Recurrencia (fase 2)
Esquema listo (`recurrence_rule` RRULE + `parent_action_id`); cada ocurrencia es una acción propia con su
evidencia. No se usa en los planes actuales (son planes de cierre de hallazgos, no rutinas).

## 8. Acceso y sesiones
- Login con correo y contraseña (argon2). El error es siempre "Correo o contraseña incorrectos": no revela si el
  correo existe, si la cuenta está inactiva o si aún no tiene contraseña.
- Bloqueo por correo + IP: 5 intentos fallidos en 15 min → 429 hasta que salen de la ventana; un login correcto
  reinicia el conteo. Configurable (`LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_MINUTES`).
- Bloqueo por IP: 30 fallos en 15 min desde la misma IP, sin importar el correo → 429 (mismo mensaje genérico).
  Evita probar una contraseña contra muchos correos. Un login correcto **no** lo reinicia. Configurable
  (`LOGIN_MAX_ATTEMPTS_PER_IP`). Las IP dentro de `LOGIN_TRUSTED_NETWORKS` (redes de la planta) no tienen este
  tope, pero sí el de correo + IP: así una mañana de errores tras el NAT no bloquea a toda la planta.
- Solo cuentan los intentos `fallido`; los rechazados por bloqueo no alargan la ventana.
- **Bloqueo atómico**: cada intento toma primero un cerrojo de fila en `login_locks` (`INSERT … ON DUPLICATE KEY
  UPDATE`, bloqueo exclusivo InnoDB hasta el commit) y solo entonces cuenta, verifica y registra. Los intentos de
  una misma IP se serializan, así peticiones simultáneas no superan el tope. La clave es un HMAC de la IP (o de
  IP + correo en redes de confianza, para no serializar a toda la planta); la tabla no guarda la IP legible.
  La espera por el cerrojo se limita a 5 s (`innodb_lock_wait_timeout`; cada petición en cola ocupa una conexión
  del pool): si se agota, el intento se registra como bloqueado (motivo `espera_cerrojo`) y la respuesta es el
  429 genérico. Se recomienda además un límite de tasa en el proxy.
- Un login que verificó la contraseña mientras se confirmaba un cambio de contraseña o una desactivación no crea
  sesión: antes de crearla relee el usuario con bloqueo de fila.
- Sesión: cookie httpOnly (JWT), SameSite=Lax, `Secure` en producción, 8 h (`SESSION_HOURS`). Cada login crea
  una fila en `user_sessions` cuyo id va en el JWT (`jti`); una sesión vale solo si existe, no está revocada ni
  vencida y el usuario está activo. `user_sessions` no guarda IP ni user-agent.
- Logout revoca solo la sesión de ese dispositivo (las demás siguen activas). Desactivar un usuario o cambiar su
  contraseña revoca **todas** sus sesiones (`revoke_all_sessions`, misma transacción que el cambio).
- Auditoría: login correcto (`user`/`login`, con id de intento y de sesión), fallido (`login_attempt`/
  `login_failed`, con motivo), bloqueado (`login_blocked`, motivo `bloqueado`, `bloqueado_ip` o `espera_cerrojo`),
  logout (id de la sesión), `password_change`, `deactivate` y `sessions_revoked` (cuántas y por qué). `audit_log`
  guarda solo el id del intento y el motivo: correo e IP quedan únicamente en `login_attempts`. Nunca se guarda la
  contraseña, el hash ni el token.
- **Migraciones y `audit_log`**: las migraciones de esquema (Alembic) no escriben en `audit_log`; su rastro es
  `alembic_version` más el historial de git (p. ej. el renombre de "coordinador" a "jefe" en S1). Una migración
  que cambie **datos de negocio** en producción sí debe registrar sus filas en `audit_log` con actor "sistema"
  (`user_id` NULL), con el diff de cada cambio.
- **IP real del cliente**: `X-Forwarded-For` solo se acepta si la conexión viene de un proxy de
  `TRUSTED_PROXIES`; se toma la última IP de la cadena que no sea un proxy de confianza. El proxy debe escribir
  solo la IP (sin puerto ni corchetes): un valor ilegible hace que se use la IP del proxy.
- **Requisito del despliegue**: configurar `TRUSTED_PROXIES` (proxy inverso) y `LOGIN_TRUSTED_NETWORKS` (IP
  pública/NAT y redes internas de la planta). Sin `TRUSTED_PROXIES`, detrás de un proxy todos los usuarios
  comparten la IP del proxy y el tope por IP los bloquea juntos. Con `ENV=production` y `TRUSTED_PROXIES` vacío
  la API arranca pero registra una advertencia al iniciar.
- Administradores iniciales solo por consola (`make create-admin`), contraseña de 12+ caracteres.
- **Alta por invitación** (admin y coordinadores de planta): el usuario nace sin contraseña y se genera un enlace
  personal de un solo uso que vence en **72 h**, donde la persona crea su contraseña (12+ caracteres). En BD se
  guarda solo el hash (sha256) del token; el enlace se devuelve una vez en la respuesta para copiarlo (el envío
  por correo queda para la fase 9). El token va en el fragmento (`PUBLIC_URL/invitacion#token`) y se envía en el cuerpo
  al aceptar, así no queda en logs de acceso. Emitir un enlace nuevo invalida el anterior; desactivar al usuario
  también. Cualquier fallo al aceptar da el mismo error genérico. `PUBLIC_URL` es obligatoria en producción.
- Todo cambio de rol global, membresía o estado activo deja diff en `audit_log` y revoca todas las sesiones del
  usuario en la misma transacción (motivos `cambio_rol`, `cambio_departamentos`, `desactivacion`,
  `reactivacion`; al aceptar una invitación, `invitacion`).
- **Cambiar mi contraseña** (cualquier usuario con sesión, en *Mi cuenta*; v0.11):
  - pide la contraseña actual y la nueva (12+ caracteres, distinta de la actual);
  - la actual se comprueba con **el mismo cerrojo y conteo que el login** (`login_locks`, `login_attempts`): un
    fallo es un intento `fallido` de ese correo + IP y al quinto responde 429, así que una sesión robada no sirve
    para adivinar la contraseña;
  - conserva la sesión desde la que se cambia y revoca **todas las demás** (motivo `cambio_contrasena_propio`);
  - auditoría: `password_change` con `{"origen": "propio"}`, `sessions_revoked`, y `login_failed` (motivo
    `contrasena_actual`) por cada fallo.
- **Restablecer la contraseña de otra persona** (Usuarios; v0.11): para quien olvidó la suya.
  - **Quién:** quien puede gestionar a esa persona (`can_reset_password` = `can_manage_user`, nunca uno mismo). El
    admin, a cualquiera; el aprobador, solo a usuarios sin rol global.
  - **No se puede:** sobre uno mismo (se usa *Cambiar mi contraseña*), sobre una persona inactiva (primero se
    reactiva) ni sobre quien aún no tiene contraseña (se usa *Reemitir invitación*).
  - **Efectos, en una transacción:**
    - borra el hash;
    - revoca todas sus sesiones (motivo `restablecer_contrasena`);
    - emite un **enlace de invitación nuevo** de un solo uso que vence en 72 h, por el mismo flujo `/invitacion`;
      los enlaces anteriores quedan revocados;
    - deja en `audit_log` el evento `password_reset` con el **motivo obligatorio** (`comentario`).
  - El enlace se muestra una vez a quien restablece; nunca va a `audit_log`. Hasta que la persona cree la nueva, su
    login falla con el error genérico de siempre.
- **Pendiente (fase 9, despliegue):** job programado que purgue `login_attempts` con más de 90 días (guarda
  correo e IP, datos personales), `user_sessions` vencidas o revocadas y `login_locks` sin uso en la ventana.

## 9. Importador (permanente)
El importador es una función **permanente** de la plataforma, no solo la migración inicial de RH y SSO.
Implementado en la fase 4 (`app/importers/excel_plan.py`, `app/services/imports.py`, `app/routers/imports.py`,
pantalla `/importar`).
- **Nunca escribe directo:** vista previa → confirmación humana → commit transaccional (registrado en `audit_log`).
- **Quién importa:** solo los aprobadores, coordinador de planta y admin (`can_manage_plans`): vista previa, confirmación, descarte y
  descarga de la plantilla. El permiso se comprueba antes de analizar el archivo. La API usa siempre "hoy" de la planta;
  la fecha de corte a mano (`as_of`) queda solo para el CLI (`make import-check`).
- **Cada archivo crea un plan nuevo** en el departamento que el usuario elige en la vista previa (debe existir y
  estar activo; el deducido del archivo es solo una sugerencia). Nunca actualiza, fusiona ni sincroniza un plan
  existente.
- **El departamento debe existir antes** (lo crea el administrador); el importador no crea departamentos.
- **Perfiles aceptados:** `hallazgo_accion` (Excel de RH) y `accion_evidencia` (Excel de SSO), más la
  **plantilla oficial**, publicada como un `.xlsx` estático descargable desde la app
  (`app/importers/plantilla_plan_accion.xlsx`, se regenera con `make template`). La plantilla tiene encabezados
  normalizados, en este orden: **N° · Hallazgo · Acción · Evidencia · Responsable · Fecha inicio · Fecha límite ·
  Estado**. Hallazgo es opcional (cada fila nace de un hallazgo de auditoría, pero puede quedar vacío); Acción y
  Fecha límite son obligatorias.
- **Formato de Infraestructura (fase 8, perfil `infraestructura`):** se reconoce por una fila que trae todos sus
  encabezados (`# · Distrito · Finca · Categoría · Actividad · Responsable · Prioridad · Fecha inicio · Fecha fin ·
  Estado`, en cualquier orden; normalizados sin tildes ni mayúsculas), aunque tenga encima un encabezado agrupado. Se
  busca antes que la plantilla y que los históricos. Mapeo fijo: Actividad → acción; Distrito, Finca y Categoría →
  sus campos (§1; más de 100 caracteres → sin ese dato, con advertencia); Prioridad → alta/media/baja (vacía o
  desconocida → media, con advertencia sin el valor). Presupuesto, Días restantes, Avance real (fórmula del estado),
  Avance esperado e Icono **no se importan**. "Responsable" trae **áreas**, no personas: se resuelven con los alias del
  departamento como cualquier nombre y, desde la fase 8b, además se guardan en `area` de cada acción (más de 100
  caracteres → sin área, con advertencia sin el valor). Los demás perfiles no tocan `area`. Si un archivo trajera
  en esa columna el nombre de una persona, quedaría como área visible para quien ve el departamento: revisarlo en el
  piloto con los Excel reales (fase 9). Estados como en los demás perfiles ("Atrasado" no se guarda: la condición se
  calcula).
- **Fechas por prioridad (decidido por el cliente, 2026-11-25; solo perfil `infraestructura`):** las filas **sin
  fecha límite no se omiten**. En la vista previa, quien importa ve cuántas faltan y fija los días por prioridad
  (alta 30, media 60, baja 90 por defecto; 1 a 365), contados desde **hoy en la planta**. Ninguna fecha calculada
  pasa de la fecha de finalización del plan: si pasa, queda en esa fecha, y la vista previa dice cuántas se
  ajustaron. La fecha final queda como `due_date` y `original_due_date`; el inicio de esas acciones es hoy, salvo
  que la fila traiga su propio inicio, que se conserva (nunca después de su fecha límite). Las filas que ya traen
  fecha la conservan (con advertencia si pasan del fin del plan). Sin decidir los días no se confirma (422). En los
  demás perfiles las filas sin fecha se siguen omitiendo. Al confirmar, el servidor vuelve a calcular todo con "hoy"
  del momento de confirmar (`apply_priority_dates` en `app/importers/excel_plan.py`); la web solo lo muestra.
- **Fecha de finalización del plan:** la vista previa de **cualquier** importación la pide y la confirmación la
  exige (§2.3); queda en el diff del lote junto con los días por prioridad y los conteos de fechas calculadas y
  ajustadas.
- **Detección explícita de perfil**, en dos pasos: (a) la plantilla oficial se reconoce por sus encabezados
  normalizados exactos (distintos de los históricos "Actividades"/"Evidencia esperada") y su mapeo es fijo, sin
  heurística; (b) los Excel con encabezados históricos, que RH y SSO comparten, se distinguen por el contenido de la
  columna A: proporción de filas tipo hallazgo ≥ 0,7 → `hallazgo_accion`; ≤ 0,3 → `accion_evidencia`. Si faltan
  columnas obligatorias, no hay filas o la proporción cae en la zona dudosa (entre 0,3 y 0,7), la vista previa
  **rechaza** el archivo (422 en español): nunca se asume `accion_evidencia` por defecto.
- **Lectura acotada del archivo subido:** máx. 10 MB, `.xlsx`/`.xlsm`. Las subidas a `/api/v1/imports` se rechazan
  por `Content-Length` (413, o 411 si falta) antes de recibir el cuerpo, incluso sin sesión; el proxy del despliegue
  debe fijar además su propio tope de cuerpo (requisito de la fase 9). Desde la fase 5 **toda** petición con cuerpo
  tiene tope: 1 MB por defecto; el tope mayor solo en las dos subidas (importador y evidencias: máx. del archivo +
  512 KB); un cuerpo por trozos sin `Content-Length` → 411 (`app/main.py`). Bomba zip: más de 100 MB descomprimidos se
  rechaza antes de abrir el libro. XML con `defusedxml`; lectura en streaming
  sin fiarse de las dimensiones declaradas por la hoja (Excel las infla por formato). Se recorren como máximo 1.000
  columnas (dos años de columnas diarias) y se deja de leer tras 200 filas vacías seguidas; más de **2.000 filas de
  acciones** se rechaza. Archivo que no es un Excel válido → 422, nunca 500.
- **Filas que no se importan** (sin fecha límite o con fecha no válida; en RH, sin acción; con datos pero sin la
  columna de la acción): la vista previa las lista con su nº de fila y motivo, y la confirmación exige **aceptarlo
  explícitamente** (queda en `audit_log`). Una fila con inicio posterior a la fecha límite se importa sin inicio
  (advertencia).
- **Responsables:** los nombres libres del Excel se emparejan con usuarios mediante la tabla persistente de alias
  (`responsible_aliases`). Los alias son **únicos por departamento** (`department_id`, `alias_normalized`), no por
  planta: el mismo nombre puede ser personas distintas en dos departamentos. Se buscan con el departamento elegido
  en la vista previa. Un alias cuyo usuario ya no puede ser responsable (`can_be_responsible`), o que apunta al
  propio importador (nadie se asigna una acción), cuenta como **sin resolver**. En la confirmación hay que decidir
  **cada** nombre sin resolver: un usuario (validado con `can_be_responsible`, nunca el propio importador) o "sin
  responsable". Los alias elegidos se escriben **solo en la transacción de confirmación** (con su `audit_log`;
  "sin responsable" no deja alias; uno existente que apuntaba a alguien no elegible se reapunta); si se descarta la
  vista previa no queda ninguno. Un nombre de más de 160 caracteres no cabe como alias: la fila se importa sin
  responsable (advertencia).
- **Confirmación:** nunca confía en filas enviadas por el navegador. El archivo se reenvía, su `sha256` debe
  coincidir con el de la vista previa (si no, 409) y el servidor lo vuelve a analizar. Decisiones: título, estado
  inicial (**borrador** por defecto, o activo), responsables, aceptación del duplicado y de las filas omitidas. Una
  sola transacción: crea el plan y sus acciones (con el estado que traían del Excel; `original_due_date` =
  `due_date`; las completadas sin `completed_at`, ver §3), guarda los alias y marca el lote como confirmado. El `#`
  del Excel se conserva como `seq` (huecos incluidos). **Cambio de la fase 8 (2026-11-25):** las filas sin N° (o
  con uno no positivo) se numeran a continuación del mayor, con una advertencia que dice cuántas (sin valores);
  solo si hay N° repetidos se renumera todo 1..n (advertencia). Los usuarios se refieren a las actividades por ese
  número (`assign_sequence`).
  Inicio del plan: la "Fecha inicio" del encabezado del Excel, o el inicio más temprano de las acciones, o la fecha
  límite más temprana.
- **Lote (`import_batches`):** nace en `preview` y termina `confirmado` (con su plan) o `descartado`. Solo quien
  creó la vista previa la confirma o descarta (para otro, 404). Confirmar o descartar un lote ya resuelto → 409.
  `report` guarda el perfil, la fecha del análisis, el nº de acciones, las advertencias y el nº y motivo de las filas
  omitidas: **nunca** las filas del Excel, los nombres de responsables ni texto libre de las celdas (las
  advertencias no repiten valores: un Status inventado puede traer un nombre o una nota de salud), porque una vista
  previa descartada no debe conservarlos; tampoco la condición ni los indicadores (se calculan, no se guardan).
  Pendiente: purgar los lotes `preview` abandonados.
- **Archivo original (fase 5):** cada importación guarda el `sha256` y el nombre original; desde la fase 5 además el
  archivo, **al confirmar** (nunca en la vista previa), con el almacenamiento de evidencias (§2.4: UUID en disco, tipo
  por contenido, endpoint autorizado). La vista previa ya valida el tipo con el mismo detector (`.xlsx` o `.xlsm`;
  el importador sigue aceptando `.xlsm` y el original se guarda tal cual), así ningún archivo pasa la vista previa y
  falla al confirmar. Puede contener datos personales: lo descargan **solo los aprobadores** (coordinadores de
  planta y, desde el 2026-12-05, el admin; ni gerencia, ni el jefe, ni el responsable), siempre como adjunto, y cada descarga queda en `audit_log`. Las importaciones
  anteriores a la fase 5 no tienen archivo: la interfaz no ofrece el botón. Conservación: no se borra nunca (como §2.4,
  decidido 2026-11-16).
- **Archivo duplicado** (mismo `sha256` que una importación **confirmada**, en cualquier departamento; las vistas
  previas descartadas no cuentan): la vista previa lo **advierte** con enlace al plan existente (el más reciente
  si hay varios) y solo continúa con **confirmación explícita** del usuario (que queda en `audit_log`). Se vuelve a
  comprobar al confirmar.
- **Condición en la vista previa:** usa los días de aviso (`warn_days`) del departamento elegido, igual que el plan
  ya importado.
- **Después de importar, el plan solo se edita en la plataforma.** Volver a importar una versión corregida del
  Excel crea otro plan; no modifica el anterior.

## 10. Vistas de solo lectura: cronograma y calendario (fase 6)
Ninguna de las dos escribe nada (no hay `audit_log`): muestran datos que ya existen, con la condición calculada en
cada respuesta (§3) y "hoy" de la planta (`hoy_planta`), nunca la fecha del navegador. Todas las fechas son `DATE`
sin hora; la web las trata como cadenas AAAA-MM-DD o días enteros en UTC (`apps/web/src/dates.ts`).
- **Cronograma del plan** (`/planes/:id?vista=cronograma`): una fila por acción en el orden del plan (N°). Barra de
  `start_date` a `due_date` (ambos días incluidos); sin fecha de inicio, un hito (rombo) en la fecha límite. Color de
  la condición, siempre acompañado de su texto en la fila. Marca en `original_due_date` si se reprogramó, marca en
  `completed_at` si está cerrada (se ve si fue antes o después del límite), canceladas atenuadas, relleno con el
  avance manual y línea "Hoy". Precisión de día: semanas y meses son solo la cabecera. El rango va de la fecha más
  temprana a la más tardía de todas esas marcas, con 7 días de margen. **No se arrastra nada:** la fecha límite solo
  la cambia un aprobador, con motivo, desde el formulario (§1.1). Clic o Enter en una fila abre el
  mismo detalle que la lista.
- **Buscar y filtrar acciones en el detalle del plan** (decidido por el cliente, 2026-12-05; Lista y Cronograma):
  - **Buscar** por N.º («12», «N.º 12», «#12»: el número exacto) o por el texto de la acción y del hallazgo, sin
    distinguir tildes ni mayúsculas; con varias palabras, deben estar todas, en cualquier orden.
  - **Filtros:** condición, estado, responsable (con **«Sin responsable»**, para encontrar las que hay que asignar),
    área, distrito, finca, categoría y prioridad. Las opciones salen del propio plan: un filtro sin datos en el plan
    no se muestra, y un valor que el plan ya no tiene (enlace viejo) se ignora.
  - **«Casi listas»:** solo las abiertas (pendiente, en proceso, en revisión) con avance ≥ 90 %, de más a menos
    avance. Sin ese atajo, el orden es el de siempre (la más urgente primero).
  - Los filtros viven en la URL (`?q=…&finca=…&responsable=ninguno&casi_listas=1`): se conservan al recargar y al
    compartir el enlace. Contador «N de M acciones» y «Limpiar filtros»; en celular se pliegan tras «Filtros (n)».
  - Solo cambian lo que se ve: la lista, el cronograma y «Reprogramar» (§1.1) usan lo filtrado. No es un permiso:
    quien ve el plan ve las mismas acciones que antes. Lógica pura en `apps/web/src/actionFilters.ts`.
- **Calendario** (`/calendario`, `GET /api/v1/calendario`): una entrada por acción en su `due_date`, de planes
  **activos** de los departamentos que el usuario puede ver (misma visibilidad que Planes; el admin, como el
  coordinador de planta, ve todos). Filtros: departamento (nunca amplía la visibilidad), "Solo mis acciones" (de las que es responsable),
  "Ocultar cerradas" (completadas) y "Mostrar canceladas" (ocultas por defecto). Rango de máximo 12 meses
  (366 días; más → 422); sin rango, el mes de hoy en la planta. Respuesta ligera: sin evidencias.

## 11. Contratistas (decidido 2026-12-05 y 2026-12-07, fase 10)

Unos 51 contratistas de servicios necesitan el «alta de proveedor crítico RSPO» (formulario **CUM-FOR-RSPO-01
v4.0**). **Los contratistas no entran a la plataforma:** mandan sus documentos por WhatsApp o correo, una **gestora**
los sube y un **revisor por tema** los acepta o rechaza. Criterio rector: el menor número de clics. Es un módulo
aparte de los planes de acción: no cuenta en indicadores ni tableros y no depende de `EVIDENCIAS_HABILITADAS`.
Se entrega en dos PR: (1) registro, permisos, revisores, importador y contrato; (2) cuestionario, bandeja «Por
revisar», pedir documentos, avisos y resumen (§11.5–§11.8).

### 11.1 Permisos (`app/domain/permissions.py`)
- Dos **marcas** por usuario, que da el admin (a cualquiera) o el Aprobador (a quien puede gestionar: usuarios sin
  rol global), en Usuarios: **«Gestor de contratistas»** y **«Revisor de contratistas»**. No se dan a un admin ni a un
  Aprobador (ya pueden todo). Cambiarlas se audita (`user`/`contractor_flags_change`) y **cierra las sesiones** de la
  persona (motivo `cambio_permisos_contratistas`); quitar la de revisor borra sus temas en la misma transacción.
  Al cambiar el rol global, quien pasa a admin o Aprobador pierde las marcas, y quien deja de poder revisar (el admin,
  o un Aprobador que vuelve a usuario sin marca) sale de sus temas, en la misma transacción y auditado.
- **Revisores por tema** (pantalla del Aprobador): Legal = secciones 1 y 6, Laboral = 2, SSO = 3, Ambiental = 4,
  Trazabilidad = 5. Se puede asignar a quien tiene la marca de revisor o es coordinador de planta (activo, no admin).
  Cada cambio se audita por usuario afectado (`user`/`contractor_topics_change`); no cierra sesiones (los temas se
  leen de la BD en cada petición).

| Puede | Quién |
|---|---|
| Ver el módulo | Aprobador (coordinador de planta o admin), gestor o revisor; siempre activo. Gerencia no (decisión 2026-12-07), salvo que se le dé una marca |
| Editar fichas, dar de alta, importar, activar/desactivar, subir contrato, responder y subir documentos | Aprobador o gestor |
| Aceptar o rechazar un requisito del tema *T* | Aprobador, o revisor asignado a *T*; **nunca quien lo envió o subió alguno de sus archivos** (tampoco el Aprobador) |
| Ver y descargar el contrato | Aprobador, gestor o revisor de Legal |
| Asignar revisores por tema | Aprobador |

La web no tiene reglas propias: el menú y los botones salen de `/auth/me` (`ver_contratistas`,
`gestionar_contratistas`, `temas_revision`, `ver_contratos`, `gestionar_revisores`), de `editable` y
`contratos_visibles` del contratista y de `permisos_contratistas_editables` de cada usuario.

### 11.2 Ficha del contratista
- **Categorías fijas** (una o varias; responde **un solo** cuestionario): Transporte de Fruta, Transporte de Aceite,
  Transporte de Personal, Maquinaria, Comedores, Seguridad y Riego.
- Contacto: empresa / nombre comercial (obligatorio, único sin distinguir mayúsculas, tildes ni espacios), contacto,
  teléfono, correo (opcional), finca, área usuaria y servicio.
- Sección 0 del formulario: razón social, NIT, representante legal, **trabajadores asignados al servicio** (definen
  qué requisitos de SSO aplican; decisión 2026-12-07) y totales, si usa subcontratistas y cuáles, **alcance de la
  actividad** (cultivo o extractora, cadena de suministro, servicio general) y nivel de riesgo (medio, alto,
  crítico).
- Datos personales: el mínimo necesario. Del representante solo el nombre (su DPI es un documento del cuestionario,
  no un dato de la ficha); nunca listas de trabajadores. Nada de esto va a correos ni a logs.
- **Activo/inactivo; nada se borra.** Un contratista inactivo no se edita ni recibe documentos hasta reactivarlo.
- Cada contratista guarda el código y la versión del cuestionario con que nació (`CUM-FOR-RSPO-01` / `4.0`).
- Toda escritura (alta, edición con diff, activar, desactivar, importación) queda en `audit_log`. **Mínimo estricto
  en el historial** (decisión del cliente al revisar el PR 1, 2026-12-07): de los datos personales —contacto,
  teléfono, correo, representante legal y NIT— el diff registra solo que cambiaron (`{"phone": "cambió"}`), sin el
  valor anterior ni el nuevo, al crear, editar e importar; los datos de la empresa (nombre, categorías, finca, área,
  servicio, alcance, riesgo, trabajadores, activo…) conservan sus valores.

### 11.3 Contrato
Lo sube solo la empresa (Aprobador o gestor): **un PDF** con número (máx. 60), inicio y fin (fin ≥ inicio). Se
guarda la historia; el **vigente** es el de inicio más reciente y se marca «Vencido» si su fin ya pasó (sin avisos de
vencimiento en la etapa 1). Archivo con `storage.stage`/`keep`, tipo por contenido, tope `EVIDENCE_MAX_MB`, servido
solo por `GET /contratistas/contratos/{id}/archivo` (`attachment`, `nosniff`, `no-store`); cada descarga se audita.
El nombre original nunca va a logs ni a `audit_log`.

### 11.4 Importador de contratistas
Vista previa → confirmación humana → commit transaccional (como §9), por `POST /contratistas/importar/vista-previa`
y `/importar/{lote}/confirmar` (reenvía el archivo; sha256 distinto = 409).
- Acepta la hoja «Contratistas» del consolidado del cliente o la **plantilla oficial**
  (`app/importers/plantilla_contratistas.xlsx`, `make template`): encabezados *Categoría* y *Empresa / nombre
  comercial* obligatorios; opcionales *N.º, También en, Servicio, Contacto, Teléfono, Correo, Finca, Área usuaria*.
  No se importan las columnas de control del consolidado; una fila marcada «No» en *¿Datos correctos?* o con
  *Corrección* se importa con advertencia (sin repetir el valor).
- **Se omiten, con motivo:** fila sin empresa, categoría vacía o desconocida, empresa repetida en el archivo y
  **empresa ya registrada** (decisión 2026-12-07: «la omite y lo avisa»; se edita en su ficha). Confirmar con
  omitidas exige marcarlo.
- Un correo inválido se importa sin correo, con advertencia. El **alcance queda en «servicio general»** (las 7
  categorías son servicios; ajuste del cliente al aprobar el plan, 2026-12-07), editable en la ficha y avisado en la
  vista previa: solo queda por completar el número de trabajadores.
- El archivo no se guarda (trae datos personales); el lote guarda nombre, sha256 y el resumen.

### 11.5 Cuestionario
Plantilla **inmutable definida en código** (`app/domain/contractor_questionnaire.py`), con una prueba que fija su
huella; una v5 sería otra constante. Cada requisito tiene clave, sección, tema, **nombre corto** (los que aparecen en
mensajes y bandeja), texto del formulario y regla de aplicabilidad. La pregunta «¿cuántos trabajadores?» de SSO no es
un requisito: es el dato de la ficha.
- **Aplicabilidad automática:** la sección 5 (Trazabilidad) solo con alcance «cadena de suministro» o «cultivo o
  extractora». SSO: comunes siempre; con **menos de 10** trabajadores asignados, Plan de Prevención, Monitor de SSO
  y Registro del monitor; con **10 o más**, Plan de SSO y Comité bipartito (decisión 2026-12-07). Sin el dato, esos
  requisitos quedan **sin determinar** y el contratista no puede quedar «Completo». Aplican 29 requisitos a un
  servicio general con menos de 10 trabajadores, 28 con 10 o más, y 7 más con Trazabilidad. Si la ficha cambia, lo
  respondido que deja de aplicar se conserva pero no cuenta (ni sale en la bandeja).
- **Responde y sube** el Aprobador o un gestor, solo en contratistas activos y requisitos que aplican (si no, 409).
- **Respuestas:**
  - **Sí** con uno o varios archivos: tipos de las evidencias (PDF, JPG, PNG, Word y Excel sin macros ni contenido
    activo; tipo por contenido, tope `EVIDENCE_MAX_MB` cada uno). La web sube **uno por petición**
    (`POST /contratistas/{id}/requisitos/{clave}/archivos`, mismo tope de cuerpo que una evidencia): el primero crea
    el envío «Sí · por revisar» y los siguientes se suman mientras siga por revisar, hasta **10 por envío**. El mismo
    archivo (sha256) repetido se rechaza (409) **solo dentro del mismo requisito** (el envío por revisar y los
    rechazados; uno reemplazado no cuenta): puede servir para varios.
  - **Sí sin archivo**, para declaraciones: **observación obligatoria** (máx. 500). La declaración firmada de la
    sección 6 exige archivo y solo admite «Sí».
  - **No** exige fecha de compromiso entre hoy de la planta y el tope de la plantilla (31/12/2027).
  - **N/A** exige explicación (máx. 500).
  - Las tres últimas van por `POST /contratistas/{id}/requisitos/{clave}/respuesta`.
- Nada se borra: cada respuesta es un envío (`contractor_submissions`, con sus archivos en `contractor_files`); el
  estado del requisito es el del último. Una respuesta nueva sobre un envío **por revisar** lo deja `reemplazada`; un
  envío **rechazado** queda en el historial. Un envío **aceptado** no se cambia (409): para corregirlo se **reabre**.
- **Quitar lo subido por error** (fase 11, decisión del cliente 2026-12-13; `permissions.can_withdraw_requirement`):
  mientras un envío esté **por revisar**, en un contratista activo y un requisito que aplica, quien subió un archivo
  (o quien envió una respuesta sin archivo) o un **Aprobador** (coordinador de planta o admin), siempre con permiso
  de gestionar contratistas (un revisor no quita nada), puede:
  - **Quitar cada archivo**, con confirmación (`DELETE /contratistas/archivos/{id}`): se borran la fila y el archivo
    físico, este **después del commit** (como retirar una evidencia). Si era el último, el envío queda `retirada`.
  - **Retirar una respuesta sin archivo** («Sí» sin archivo, «No», «N/A»; `POST /contratistas/envios/{id}/retirar`):
    el envío queda `retirada`. Una respuesta con archivos se retira quitándolos uno a uno (409).
  Un envío `retirada` es como uno reemplazado: nunca es el último de su requisito ni cuenta como archivo repetido, así
  que el requisito vuelve a lo que tenía antes (sin respuesta → «Lo que falta»; un rechazado o reabierto anterior
  vuelve a ser el estado, y su aviso `contratista_rechazado` sigue en pie si el job no lo descartó mientras el envío
  nuevo estaba por revisar; un aceptado que se renovaba vuelve a ese aceptado y su compromiso no cambia). Si quedan
  archivos, el «Vence el» del envío se conserva (el revisor lo corrige al aceptar). Quien solo revisa recibe 403
  antes de cualquier otra comprobación; el cerrojo del contratista es la primera lectura de la transacción, así que
  quitar el último archivo ve uno que otra persona subió mientras se esperaba (nunca un retirado con archivos). Lo **aceptado o
  rechazado no se quita** (409): lo aceptado se corrige con «Reabrir». `audit_log`: `contractor_file`/`withdraw` con
  envío, tipo, tamaño y sha256, y `contractor_submission`/`withdraw` con `status [por_revisar, retirada]` y
  requisito; **nunca** el nombre del archivo. La exportación lo rotula «Retirado» y lo trata como reemplazado.
- **Reabrir** (etapa 2, 2026-12-08; `POST /contratistas/envios/{id}/reabrir`, `permissions.can_reopen_requirement`):
  solo el **Aprobador** (coordinador de planta o admin), con **motivo obligatorio** (máx. 500), sobre el último envío
  de un requisito que aplica, si está **aceptado** y el contratista está activo (409 si no). Nadie reabre lo que envió
  o subió (403). Pasa a `reabierta` (con quién, cuándo y motivo en su fila): cuenta como **falta**, entra en «Pedir
  documentos» y en «Lo que falta», y el mismo archivo (sha256) se rechaza como en un rechazado. `audit_log`:
  `contractor_submission`/`reopen` con estado y requisito; el motivo, solo en su fila.
- **«Vence el»** (etapa 2): fecha opcional de un «Sí» (licencias, patente, DPI, RTU…), desde hoy de la planta. Se
  indica al subir el primer archivo o mientras siga por revisar, y el revisor puede fijarla o corregirla al aceptar
  (solo en un «Sí», 422 si no). Va en el diff de `audit_log` (`expires_on`). Un aceptado con la fecha **ya pasada**
  cuenta como **falta** (calculado con `today`, nunca guardado): el contratista deja de estar Completo y el requisito
  se ve «Vencido» (rojo) y entra en «Lo que falta»; con 0–30 días, «Vence pronto» (naranja). La lista muestra cuántos
  documentos vencen pronto y cuántos están vencidos por contratista.
  **Renovar:** un aceptado vencido o que vence en 0–30 días admite un envío nuevo sin reabrirlo (el aceptado queda en
  el historial; mientras el nuevo está por revisar, el requisito cuenta como por revisar). El mismo archivo (sha256)
  se rechaza. Al aceptar, solo una fecha **nueva** se valida (≥ hoy): la que se indicó al subir puede haber pasado
  mientras esperaba, y entonces el documento queda aceptado y vencido.
- `audit_log`: requisito, respuesta, fecha de compromiso, estado, tipo, tamaño y sha256. **Nunca** el nombre del
  archivo ni los textos libres (explicación, observación, motivo), que quedan solo en su fila. Ver o descargar un
  archivo (`GET /contratistas/archivos/{id}`, `?vista=true` para la vista previa) se audita (`view`/`download`).
  Lo ven y descargan el Aprobador, los gestores y los revisores del tema.

### 11.6 Revisión, bandeja y estado
- Bandeja **«Por revisar»** (`/contratistas/revisar`, `GET /contratistas/por-revisar`): lo de los temas de quien
  revisa, de contratistas activos y requisitos que aplican, **sin lo que envió o subió**, lo más antiguo primero.
  Vista previa segura: imágenes con `blob:` y PDF dibujado en canvas con `pdfjs-dist` (sin iframe ni object, sin
  relajar la CSP; worker servido desde la propia app, sin WebAssembly ni XFA); Word y Excel se descargan.
  **Aceptar** (`POST /contratistas/envios/{id}/aceptar`) o **Rechazar con motivo** (`…/rechazar`, máx. 500), y pasa
  sola al siguiente. Solo se revisa lo que está por revisar, de un contratista activo y en un requisito que sigue aplicando (409 si
  no).
- Estado calculado, nunca guardado: **Completo** (todo lo aplicable chequeado y ficha completa: razón social, NIT,
  representante legal, trabajadores asignados, alcance y nivel de riesgo), **Con compromisos** (todo chequeado y algún
  «No» aceptado) o **Pendiente**; con «N de M requisitos chequeados» en la lista y la ficha (sin los vencidos).
- **«Por revisar» en la ficha** (etapa 2): quien **solo revisa** (revisor sin ser gestor ni Aprobador) ve y cuenta
  solo lo que puede revisar, como en su bandeja (`por_revisar_propios` en la ficha); gestores y Aprobadores, todo lo
  por revisar.

### 11.7 Pedir documentos
Un clic en la ficha: enlace `wa.me` y `mailto:` con un mensaje armado (saludo al contacto, empresa y los **nombres
cortos** de lo que no tiene respuesta o fue rechazado). La plataforma no envía nada: lo envía la gestora desde su
WhatsApp o su correo. **Pedir un solo documento** (fase 11): en cada requisito que falta (sin respuesta, rechazado,
reabierto o vencido), dos botones compactos (WhatsApp y correo) con un mensaje **solo de ese requisito** (su nombre
corto; asunto «Documento pendiente: … — empresa»); los botones generales de la ficha siguen pidiendo todo lo que
falta. Misma regla de teléfono y correo; lógica en `src/contractorMessages.ts`. Teléfono: el primero si hay varios; a uno local de 8 dígitos se le antepone el código de país
(`CONTRACTOR_PHONE_COUNTRY_CODE`, 502 por defecto); con «+» o «00» se respeta. Sin teléfono válido, sin correo o sin
nada que pedir, el botón no aparece.

### 11.8 Avisos y resumen
Con el sistema de §5, **solo conteos y enlaces** (nunca nombres de contratistas ni de requisitos, ni textos):
- **`contratistas_por_revisar`**: el job lo genera una vez por día de la planta para cada persona **asignada a algún
  tema** (revisor o coordinador asignado) y para cada **coordinador de planta activo**, con N > 0 documentos (sin los
  propios). N cuenta los temas asignados y, para el coordinador, también los documentos que **ningún revisor asignado
  puede revisar**: los de **temas sin revisor** (sin asignados, o todos inactivos o sin la marca ni el rol) y los que
  enviaron o subieron todos los asignados del tema (nadie revisa lo propio). Nunca el admin. Clave
  `contratistas_por_revisar:u{id}:{fecha}` (uno por persona y día aunque sume las dos cosas). Antes de enviar se
  recalcula N: si llegó a 0 (revisado o el tema ya tiene revisor), se descarta; el correo dice «Tienes N documentos
  por revisar» con enlace a `/contratistas/revisar`. En «Revisores por tema», cada tema sin revisor lo avisa: «Este
  tema no tiene revisor: lo revisa el Aprobador» (ajuste del 2026-12-08, tras la prueba exploratoria).
  **El «Por revisar» del inicio** (fase 11; `GET /contratistas/por-revisar/mios`, `permisos.revisa_contratistas_inicio`)
  usa **esta misma regla** (`contractor_answers.pending_items_for`, que también da N al aviso; desde la fase 11 un
  tema asignado sin la marca de revisor no cuenta, como en la bandeja): un Aprobador no ve
  como suyos los documentos de un tema que tiene revisor (Legal, Laboral, SSO…), y nadie ve lo que envió o subió. La
  bandeja `/contratistas/revisar` no cambia (el Aprobador sigue viendo todo lo que puede revisar).
- **`contratista_rechazado`**: evento en la transacción del rechazo, a cada gestor activo menos quien rechazó, con
  enlace a `/contratistas/{id}` (en `data` solo los ids). Se descarta si el requisito ya tiene un envío nuevo, el
  contratista está inactivo o el destinatario ya no gestiona contratistas.
- **Vencimientos** (etapa 2, 2026-12-08; job, `app/services/contractor_expiries.py`), a cada **gestor activo** (nunca
  el admin), con fecha y enlace a `/contratistas/{id}` (en `data` solo ids y la fecha):
  - **`contrato_por_vencer`**: contrato **vigente** de un contratista activo con 1–30 días para su fin (si el job no
    corrió justo a los 30 días, sale el primer día dentro de la ventana); **`contrato_vence_hoy`**: el día del fin.
    Uno de cada tipo por contrato y fecha de fin (`{tipo}:u{id}:r{contrato}:{fin}`).
  - **`documento_por_vencer`**: el último envío de un requisito que aplica, **aceptado**, con 0–30 días para su
    «Vence el». Uno por envío y fecha.
  - Se descartan antes de enviar si el contrato ya no es el vigente o cambió su fin, el documento se reabrió, se
    reemplazó o cambió su fecha, el contratista está inactivo o el destinatario ya no gestiona contratistas.
- **Resumen** (`GET /contratistas/resumen`, en la lista): por categoría, completos, con compromisos y pendientes
  (solo activos; uno en dos categorías cuenta en ambas), y documentos por revisar por tema.

### 11.9 Fuera de la etapa 1
Enlace para que el contratista suba sus documentos y la encuesta de 15 preguntas (siguen fuera hasta que el cliente
los pida, 2026-12-08). Reabrir un requisito, los avisos de vencimiento y los compromisos como plan de acción (§11.10)
llegaron en la etapa 2 (2026-12-08).

### 11.10 Compromisos como plan de acción (decisión del cliente, 2026-12-08)
- **Plan y departamento:** el plan «Compromisos de contratistas» (activo, desde el día en que se crea hasta el tope de
  la plantilla, 31/12/2027) vive en un departamento de tipo **`contratistas`** («Contratistas», código `CONTR`) que
  crea el sistema; el admin no pone ni quita ese tipo (422/409). Fuera de indicadores, tableros de alcance, inicio y
  resúmenes semanales (§4). Lo ven sus miembros, el Aprobador y gerencia **solo con marca** de contratistas.
- **Responsable** (`PUT /contratistas/compromisos/responsable`, Aprobador, en «Revisores por tema»): una persona activa
  con la marca de gestora (nunca el admin). Al elegirla, en una transacción auditada: crea si falta el departamento
  y el plan, le da la membresía `responsable` y le pasa las acciones abiertas sin responsable o de la anterior (aviso
  `asignada`). Sin responsable (se puede quitar; no crea nada), las acciones nacen «Sin responsable» y la pantalla lo
  advierte; también si la elegida dejó de poder serlo (inactiva, sin la marca o sin la membresía). La membresía solo
  se añade (da permisos, no quita: no cierra sesiones); la gestora anterior la conserva hasta que se la quiten en
  Usuarios. Las acciones siguen en «Mis acciones», calendario y avisos de plazo de la gestora como cualquier otra.
- **Aceptar un «No»** con fecha de compromiso crea la acción: hallazgo «<Empresa>: falta <nombre corto>», acción
  «Presentar <nombre corto>», fecha límite = compromiso (`original_due_date` igual), inicio = hoy (o la fecha de
  compromiso si se acepta después de ella: nunca inicio posterior al límite), categoría = tema
  (Legal, SSO…), área = categorías del contratista («, », máx. 100), finca = la del contratista. Un «No» aceptado se
  puede volver a responder (llega el documento, otra fecha o N/A). Mientras el nuevo envío está por revisar, el
  requisito cuenta como por revisar.
  - Otro «No» aceptado con **otra fecha** reprograma la acción abierta con motivo «Nueva fecha de compromiso aceptada
    en Contratistas» (`original_due_date` no cambia; aviso `fecha_cambiada`).
  - Un **«Sí»** aceptado la **cierra sola** (§2.2.1, excepción).
  - Un **«N/A»** aceptado, **reabrir** el «No», un requisito que **deja de aplicar** por un cambio de ficha o el
    contratista **desactivado** la **cancelan** con un comentario fijo («Aceptado como N/A en Contratistas»,
    «Requisito reabierto en Contratistas», «El requisito ya no aplica en Contratistas», «Contratista desactivado en
    Contratistas»). Reabrir un «Sí» deja la acción cumplida como historia; un «No» posterior crea otra. Reactivar un
    contratista no recrea acciones: se crean al aceptar su próximo «No».
  - **Nadie acepta un envío cuyo compromiso abierto tiene a su nombre** (403; rechazarlo sí puede): aceptarlo
    cerraría, cancelaría o reprogramaría su propia acción (regla 2).
- **`audit_log`** de esas acciones (crear, reprogramar, cerrar, cancelar): **nunca** el hallazgo ni el texto de la
  acción (llevan el nombre de la empresa, a veces el de una persona); sí `contractor_id`, `requirement_key` y los demás
  campos. Vínculo en `contractor_commitments`; configuración en `contractor_settings` (una fila).
- **Resumen del módulo** (`GET /contratistas/resumen` → `compromisos`): abiertos, por vencer y vencidos, con enlace al
  plan solo para quien lo puede ver.

### 11.11 Exportación para auditoría (decisión del cliente, 2026-12-08)
- **Excel de todos los contratistas** (`GET /contratistas/exportar`, botón «Exportar Excel» en la lista): Aprobador,
  admin, gestores y revisores de Legal (quienes ven contratos; los demás, 403). Activos e inactivos, con empresa,
  categorías, activo, estado, avance «N de M», contrato vigente (número, fin, vigente/vencido), compromisos abiertos
  (§11.10) y **una columna por requisito** (`S1-03 Nombre corto`: Aceptado, Por revisar, Rechazado, Reabierto, Falta,
  «No · dd/mm/aaaa», N/A, No aplica, Vencido, Falta un dato de la ficha). **Sin datos personales:** nunca contacto,
  teléfono, correo, NIT ni representante legal. Textos que empiezan con `= + - @` llevan un apóstrofo (no se
  interpretan como fórmula).
- **Expediente ZIP de un contratista** (`GET /contratistas/{id}/expediente`, «Descargar expediente» en la ficha):
  solo lo que quien descarga **ya puede ver**: los documentos **aceptados** (último envío, requisito que aplica) de
  los temas que puede descargar (§11.6) y el contrato vigente si ve contratos. Nombres saneados por requisito
  (`S1-03_Patente-de-comercio/01.pdf`, `contrato/01.pdf`; extensión por el tipo validado, **nunca el nombre
  original**) y `resumen.xlsx` (código, requisito, tema, estado, respuesta, revisor, fecha de revisión, compromiso,
  vence el, archivos incluidos). Quien no ve ningún documento (revisor sin temas), 403; fuera del módulo, 404. El ZIP
  se arma en un temporal que se borra al terminar de enviarlo o si se corta la descarga (y, de respaldo, cualquier
  expediente temporal de más de una hora al armar el siguiente).
- **`audit_log`** de cada descarga: `contractor`/`export` (`entity_id` 0, n.º de contratistas) y
  `contractor`/`export_dossier` (n.º de archivos y si incluyó el contrato), sin nombres de archivo ni de empresas.

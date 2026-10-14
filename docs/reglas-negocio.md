# Reglas de negocio

Estado: **propuesta v0.1**. Los puntos marcados ❓ se confirman con el cliente en el levantamiento.

## 1. Qué es una acción
Una fila del Excel actual. Campos separados (en Excel se mezclaban según el departamento):

| Campo | Significado | RH hoy | SSO hoy |
|---|---|---|---|
| `finding` | Hallazgo / no conformidad detectada | col. "Actividades" | (vacío) |
| `action_text` | Qué se hará para corregirlo | col. "Evidencia esperada" | col. "Actividades" |
| `expected_evidence` | Qué documento demuestra el cierre | (vacío) | col. "Evidencia esperada" |

Opcionales: `finding_type` (NC mayor, NC menor, observación, NC interna, mejora), cláusula de la norma
(p. ej. RSPO P&C 2018 · 6.2.2), prioridad, avance manual.

## 2. Estado (lo registra una persona)
`pendiente → en_progreso → en_revision → completada`, más `cancelada`.
- Pasar a `en_revision` exige al menos una evidencia adjunta.
- Solo coordinador/admin aprueba (→ `completada`) o rechaza (→ `en_progreso`, con comentario).
- Nadie aprueba su propia acción.
- Reabrir una completada, cancelar o reactivar una cancelada exige comentario.
- El responsable puede devolver una acción de `en_progreso` a `pendiente`.

## 3. Condición (la calcula el sistema, no se guarda)
| Condición | Regla |
|---|---|
| `cancelada` | estado cancelada |
| `cumplida` | completada y `completed_at` ≤ `due_date`, o importada sin fecha (esta última no suma en "oportunidad") |
| `cumplida_tarde` | completada y `completed_at` > `due_date` |
| `en_revision` | en revisión enviada a tiempo; si se envió tarde y ya venció → `vencida` |
| `vencida` | no cerrada y hoy > `due_date` |
| `por_vencer` | no cerrada y faltan ≤ N días (N = `departments.warn_days`, por defecto 7) ❓ |
| `al_dia` | resto |

`completed_at` = fecha de envío de la evidencia que fue aprobada (la demora del revisor no penaliza) ❓.

**Fechas vs. marcas de tiempo.** Plazos y fechas de negocio (`due_date`, `completed_at`…) son `DATE` en la zona de
la planta (`PLANT_TZ`); "hoy" = `plant_today()`. Las marcas de tiempo técnicas (`created_at`, `updated_at`,
`audit_log.at`, `uploaded_at`…) se guardan en **UTC** (en código: `utcnow()`, nunca `datetime.now()` sin zona) y se convierten a `PLANT_TZ`
solo para mostrar.

## 4. Indicadores
- **Cumplimiento a la fecha** (KPI principal) = completadas con vencimiento ≤ hoy / acciones con vencimiento ≤ hoy.
- **Avance del plan** = completadas / total.
- **Oportunidad** = completadas a tiempo / completadas.
- Canceladas se excluyen de todo. ❓ ¿Cuenta una completada tarde como cumplida? Propuesta: sí en cumplimiento,
  no en oportunidad.
- **Avance esperado** = tiempo transcurrido entre inicio y vencimiento (idéntico a la columna K del Excel).

## 5. Alertas (job diario, una vez, idempotente por `dedupe_key`)
- Al responsable: asignación nueva, faltan N días, vence hoy, venció (y recordatorio semanal mientras siga vencida ❓).
- Al coordinador: evidencia pendiente de revisión, resumen semanal de su departamento.
- A gerencia: resumen semanal consolidado ❓.
- Cambio de fecha límite: notifica al responsable y queda en `audit_log` con motivo.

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
- Bloqueo: 5 intentos fallidos en 15 min para el mismo correo + IP → 429 hasta que salen de la ventana; un login
  correcto reinicia el conteo. Configurable (`LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_MINUTES`).
- Sesión: cookie httpOnly (JWT), SameSite=Lax, `Secure` en producción, 8 h (`SESSION_HOURS`).
- Auditoría: login correcto (`user`/`login`), fallido (`login_attempt`/`login_failed`, con motivo), bloqueado
  (`login_blocked`) y logout. `audit_log` guarda solo el id del intento y el motivo: correo e IP quedan únicamente
  en `login_attempts`. Nunca se guarda la contraseña ni el hash.
- **Limitaciones aceptadas en el sprint 0:** (a) el logout borra la cookie pero no revoca el JWT en el servidor:
  un token copiado sirve hasta que expira (8 h); (b) el bloqueo no es atómico: peticiones simultáneas pueden
  superar el tope de 5 por unos pocos intentos. Se resuelven con `users.session_version` (revocación al salir o
  cambiar contraseña) y un bloqueo por fila/`GET_LOCK` por correo+IP.
- Administradores iniciales solo por consola (`make create-admin`), contraseña de 12+ caracteres.
- **Pendiente (sprint de despliegue):** purgar `login_attempts` con más de 90 días (guarda correo e IP, datos
  personales) mediante un job programado; y tomar la IP real de `X-Forwarded-For` solo desde el proxy de confianza.

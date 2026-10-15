# Reglas de negocio

Estado: **v0.2** (decisiones de la reunión con el cliente, registradas el 2026-10-15). Los puntos marcados ❓
siguen abiertos; los marcados **PENDIENTE** los debe decidir el cliente: no se implementa una solución propia (como mucho, el
valor provisional que se indique). La numeración de secciones se conserva porque el código cita `§8`.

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

### 1.1 Plazo
- El plazo es **variable por acción** (normalmente de 1 a 3 meses); no hay un plazo fijo por departamento ni por
  tipo de hallazgo (los plazos RSPO de §6 son solo referencia).
- Al crear una acción, la interfaz ofrece atajos **+1 / +2 / +3 meses** que llenan
  `due_date`; el valor queda editable antes de guardar. Es solo una ayuda de captura: lo guardado es la fecha.
- ❓ Desde qué fecha cuentan los atajos: ¿fecha de inicio o hoy? (`start_date` admite nulo).
- ❓ Fin de mes (p. ej. 31-ene + 1 mes): propuesta, último día del mes destino (28/29-feb).
- Después de creada, `due_date` cambia solo con motivo; `original_due_date` no cambia nunca.

## 2. Roles, aprobación y estado

### 2.1 Roles (aprobación centralizada)
| Rol | Alcance | Qué hace |
|---|---|---|
| **Coordinador de planta** | todos los departamentos | define las actividades, las asigna a responsables y es el **único** que aprueba o rechaza evidencias |
| Jefe de departamento | su departamento | ve el avance de su departamento |
| Responsable | sus acciones | ejecuta la acción y sube la evidencia |
| Administrador | sistema | crea departamentos (decidido) y usuarios (❓); **no** aprueba evidencias |

- Se mantiene: **nadie aprueba su propia acción**.
- **PENDIENTE:** quién aprueba cuando el coordinador de planta está ausente (vacaciones, incapacidad).
- **PENDIENTE:** quién aprueba las acciones que ejecuta el propio coordinador de planta (no puede aprobarlas él).
  Mientras no se decida, el sistema no ofrece ninguna vía para aprobarlas (consecuencia de "nadie aprueba su
  propia acción"; no es una regla acordada).
- ❓ ¿Alguien además del coordinador de planta (jefe, admin) puede crear acciones o importar planes?

### 2.2 Estado (lo registra una persona)
`pendiente → en_progreso → en_revision → completada`, más `cancelada`.
- Pasar a `en_revision` exige al menos una evidencia adjunta.
- Solo el coordinador de planta aprueba (→ `completada`) o rechaza (→ `en_progreso`, con comentario).
- Nadie aprueba su propia acción.
- Reabrir una completada, cancelar o reactivar una cancelada exige comentario. ❓ Quién puede hacerlo: ¿solo el
  coordinador de planta o también el admin? (v0.1: coordinador o admin).
- El responsable puede devolver una acción de `en_progreso` a `pendiente`.

## 3. Condición (la calcula el sistema, no se guarda)
| Condición | Regla |
|---|---|
| `cancelada` | estado cancelada |
| `cumplida` | completada y `completed_at` ≤ `due_date`, o importada sin fecha (esta última no suma en "oportunidad") |
| `cumplida_tarde` | completada y `completed_at` > `due_date` |
| `en_revision` | en revisión enviada a tiempo; si se envió tarde y ya venció → `vencida` |
| `vencida` | no cerrada y hoy > `due_date` |
| `por_vencer` | no cerrada y faltan ≤ N días (**PENDIENTE** el valor de N; ver abajo) |
| `al_dia` | resto |

`completed_at` = fecha de envío de la evidencia que fue aprobada (la demora del revisor no penaliza) ❓.

**PENDIENTE — umbral de "por vencer".** Propuesta al cliente: avisos a **15 y a 3 días** del vencimiento. Falta
decidir si `por_vencer` empieza a 15 días y qué cambia a 3 (¿solo el aviso por correo o también la condición?) y
si el umbral es de planta o por departamento. Hasta entonces el código conserva `departments.warn_days`
(por defecto 7) como valor provisional.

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
- Al responsable: asignación nueva, faltan N días (N **PENDIENTE**, ver §3), vence hoy, venció (y recordatorio
  semanal mientras siga vencida ❓).
- Al coordinador de planta: evidencia pendiente de revisión (de todos los departamentos).
- Resumen semanal por departamento ❓: ¿al jefe de departamento, al coordinador de planta o a ambos?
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
  `login_failed`, con motivo), bloqueado (`login_blocked`, motivo `bloqueado`, `bloqueado_ip` o `espera_cerrojo`), logout (id de la
  sesión), `password_change`, `deactivate` y `sessions_revoked` (cuántas y por qué). `audit_log` guarda solo el id
  del intento y el motivo: correo e IP quedan únicamente en `login_attempts`. Nunca se guarda la contraseña, el
  hash ni el token.
- **IP real del cliente**: `X-Forwarded-For` solo se acepta si la conexión viene de un proxy de
  `TRUSTED_PROXIES`; se toma la última IP de la cadena que no sea un proxy de confianza. El proxy debe escribir
  solo la IP (sin puerto ni corchetes): un valor ilegible hace que se use la IP del proxy.
- **Requisito del despliegue**: configurar `TRUSTED_PROXIES` (proxy inverso) y `LOGIN_TRUSTED_NETWORKS` (IP
  pública/NAT y redes internas de la planta). Sin `TRUSTED_PROXIES`, detrás de un proxy todos los usuarios
  comparten la IP del proxy y el tope por IP los bloquea juntos. Con `ENV=production` y `TRUSTED_PROXIES` vacío
  la API arranca pero registra una advertencia al iniciar.
- Administradores iniciales solo por consola (`make create-admin`), contraseña de 12+ caracteres.
- **Pendiente (sprint de despliegue):** job programado que purgue `login_attempts` con más de 90 días (guarda
  correo e IP, datos personales), `user_sessions` vencidas o revocadas y `login_locks` sin uso en la ventana.

## 9. Importador (permanente)
El importador es una función **permanente** de la plataforma, no solo la migración inicial de RH y SSO.
- **Nunca escribe directo:** vista previa → confirmación humana → commit transaccional (registrado en `audit_log`).
- **Cada archivo crea un plan nuevo** en el departamento que el usuario elige en la vista previa. Nunca actualiza,
  fusiona ni sincroniza un plan existente.
- **El departamento debe existir antes** (lo crea el administrador); el importador no crea departamentos.
- **Perfiles aceptados:** `hallazgo_accion` (Excel de RH), `accion_evidencia` (Excel de SSO) y la **plantilla
  oficial**, descargable desde la app. Un archivo que no encaje en ningún perfil se rechaza en la vista previa.
- **Responsables:** los nombres libres del Excel se emparejan con usuarios mediante la tabla persistente de alias
  (`responsible_aliases`). Los nombres desconocidos se resuelven en la vista previa (elegir el usuario) y el
  emparejamiento queda guardado como alias para las siguientes importaciones.
- **Archivo original:** se guarda asociado al plan creado (mismas reglas que las evidencias: nombre en disco = UUID,
  validar MIME y tamaño, servir solo por endpoint autorizado).
- **Después de importar, el plan solo se edita en la plataforma.** Volver a importar una versión corregida del
  Excel crea otro plan; no modifica el anterior.
- ❓ Importar dos veces el mismo archivo (mismo `sha256`): ¿advertir en la vista previa, bloquear o permitir?

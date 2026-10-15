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
| 1 | Departamentos (los crea el admin), usuarios y roles: **coordinador de planta** (define, asigna y aprueba en todos los departamentos), jefe de departamento (ve su avance), responsable; planes y acciones (CRUD) con atajos de plazo +1/+2/+3 meses + audit_log | cada cambio deja diff en historial; el coordinador de planta crea y asigna acciones en cualquier departamento |
| 2 | Condición calculada, tabla del plan con chips, tarjetas KPI como en el Excel | los 9 vencidos de SSO aparecen en rojo |
| 3 | Importador **permanente**: vista previa, elección del departamento (existente), perfiles RH/SSO + **plantilla oficial** descargable, **tabla de alias** persistente (desconocidos se resuelven en la vista previa), **archivo original** guardado con el plan; cada importación crea un plan nuevo | RH (20) y SSO (23) importados sin reescribir nada; un archivo con la plantilla oficial se importa en un tercer departamento; reimportar crea otro plan, no toca el anterior |
| 4 | Flujo de evidencias: subir → revisar → aprobar/rechazar | no se puede completar sin evidencia aprobada |
| 5 | Gantt del plan y calendario | comparación lado a lado con el Excel |
| 6 | Alertas por correo (job diario) + notificaciones en la app | correr el job 2 veces no duplica correos |
| 7 | Exportar a Excel/PDF, despliegue, backups, piloto con RH y SSO | restauración de backup probada |

Ya hecho (sprint −1): análisis de los Excel, reglas de negocio, modelo de datos, importador con 39 tests.

### Decisiones de la reunión con el cliente (2026-10-15)
- Aprobación centralizada en el **coordinador de planta** (todos los departamentos). Jefes de departamento ven su
  avance; responsables ejecutan y suben evidencia. Nadie aprueba su propia acción.
- Plazos variables por acción (normalmente 1 a 3 meses), con atajos +1/+2/+3 meses al crear.
- Importador permanente: cada archivo → plan nuevo en un departamento existente; perfiles RH, SSO y plantilla
  oficial; tabla de alias; archivo original guardado; después solo se edita en la plataforma.
- Solo existen los Excel de RH y SSO; no hay archivo maestro. La planta tiene más de 7 departamentos.

### Impacto de las decisiones del cliente en el alcance (para decidir)
Detalle en `docs/reglas-negocio.md` v0.2. Estos cambios mueven alcance entre sprints o tocan lo ya
construido; ninguno se ejecuta sin tu decisión:
1. **Modelo de roles (S1).** Hoy el rol "coordinador" es **por departamento** (`user_departments.role`) y
   `users.global_role` no tiene coordinador. El coordinador de planta es un rol de **toda la planta**: hace falta
   un rol global nuevo y decidir qué pasa con `dept_role` (¿"coordinador" pasa a "jefe"?). Requiere migración.
   El comentario de `Department.warn_days` ("umbral propio") queda sujeto al punto 6.
2. **Aprobación sin admin (S4).** `app/domain/workflow.py` hoy deja aprobar, reabrir y cancelar a "coordinador o
   administrador" (docstring y mensaje de error de la línea 54). La regla nueva: solo el coordinador de planta
   aprueba/rechaza. ¿El admin conserva cancelar y reabrir? Se ajusta en S4 (o antes, en S1, si los permisos se
   implementan ahí).
3. **Almacenamiento de archivos se adelanta a S3.** Guardar el archivo original del importador necesita el
   almacenamiento seguro de archivos (UUID en disco, MIME/tamaño, endpoint autorizado) que estaba en S4 con las
   evidencias. Opción A: construirlo en S3 (S3 crece, S4 se aligera). Opción B: en S3 solo guardar el `sha256` y
   adjuntar el archivo en S4.
4. **Plantilla oficial (S3).** Es trabajo nuevo: diseñar sus columnas, añadir un tercer perfil al importador y un
   endpoint de descarga. Puede no caber en una semana junto con el punto 3; candidata a pasar a S7 si aprieta.
   Además: hoy `detect_profile` nunca rechaza por perfil (si duda, cae en `accion_evidencia`); hay que añadir
   detección y rechazo explícitos. `CLAUDE.md` habla de "dos perfiles": actualizarlo cuando se apruebe la plantilla.
5. **Departamento elegido y alias (S3).** Hoy el importador deduce el departamento del propio archivo; pasa a ser
   solo una sugerencia y al confirmar `import_batches.department_id` es obligatorio. Los alias
   (`responsible_aliases.alias_normalized`) son únicos en toda la planta: con más de 7 departamentos, ¿alcanza o
   deben ir por departamento (dos "Fredy" distintos)?
6. **Umbral "por vencer" (S2 y S6).** PENDIENTE del cliente (propuesta 15 y 3 días). S2 puede avanzar con el valor
   provisional (7) y S6 depende de la decisión.
7. **Aprobador suplente y acciones del propio coordinador (S4).** PENDIENTE del cliente; sin decisión, S4 no
   puede cerrar esas acciones.

## Definición de MVP para el piloto
RH y SSO usando la plataforma 4 semanas en paralelo al Excel; al final, el Excel se congela.

## Preguntas para el cliente (levantamiento)
1. ¿"Leonardo" y "Fredy" ejecutan las acciones o coordinan? ¿Quién más ejecuta?
2. ~~¿Quién aprueba las evidencias?~~ Resuelto: el coordinador de planta. **Abierto:** ¿quién aprueba si está
   ausente? ¿Quién aprueba las acciones que él mismo ejecuta?
3. ¿De qué auditoría salen estos hallazgos (inicial, anual, interna)? ¿Fecha de reunión de cierre? ¿Tipo de NC?
4. ~~¿Existe el archivo maestro?~~ Resuelto: no existe; más de 7 departamentos. **Abierto:** lista exacta de
   departamentos y quién es el jefe de cada uno.
5. Umbral "por vencer": propuesta de avisos a 15 y a 3 días, **pendiente** de confirmar. ¿Igual para todos?
6. ¿Una acción completada tarde cuenta como cumplida?
7. ¿Servidor propio o nube? ¿Correo corporativo (SMTP / Microsoft 365 / Google)?
8. ¿País de la planta? (define la ley de datos personales y la zona horaria).
9. ¿Cuánto tiempo hay que conservar las evidencias? ¿Tamaño típico (fotos, PDF)?
10. ¿Quién paga y administra el hosting después de la entrega? ¿Soporte mensual?
11. Resumen semanal por departamento: ¿al jefe de departamento, al coordinador de planta o a ambos?
12. Importar dos veces el mismo archivo: ¿advertir, bloquear o permitir?
13. ¿Alguien además del coordinador de planta (jefe, admin) puede crear acciones o importar planes? ¿Quién crea
    los usuarios nuevos (p. ej. responsables que aparecen en un Excel)?
14. Atajos de plazo +1/+2/+3 meses: ¿desde la fecha de inicio o desde hoy?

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
| 1 | Departamentos, usuarios con rol por departamento, planes y acciones (CRUD) + audit_log | cada cambio deja diff en historial |
| 2 | Condición calculada, tabla del plan con chips, tarjetas KPI como en el Excel | los 9 vencidos de SSO aparecen en rojo |
| 3 | Importador con vista previa, perfiles de columnas, alias de responsables | RH (20) y SSO (23) importados sin reescribir nada |
| 4 | Flujo de evidencias: subir → revisar → aprobar/rechazar | no se puede completar sin evidencia aprobada |
| 5 | Gantt del plan y calendario | comparación lado a lado con el Excel |
| 6 | Alertas por correo (job diario) + notificaciones en la app | correr el job 2 veces no duplica correos |
| 7 | Exportar a Excel/PDF, despliegue, backups, piloto con RH y SSO | restauración de backup probada |

Ya hecho (sprint −1): análisis de los Excel, reglas de negocio, modelo de datos, importador con 36 tests.

## Definición de MVP para el piloto
RH y SSO usando la plataforma 4 semanas en paralelo al Excel; al final, el Excel se congela.

## Preguntas para el cliente (levantamiento)
1. ¿"Leonardo" y "Fredy" ejecutan las acciones o coordinan? ¿Quién más ejecuta?
2. ¿Quién aprueba las evidencias? ¿Hay un rol de "verificador" (p. ej. coordinador RSPO) distinto al jefe de área?
3. ¿De qué auditoría salen estos hallazgos (inicial, anual, interna)? ¿Fecha de reunión de cierre? ¿Tipo de NC?
4. ¿Existe el archivo maestro "CRONOGRAMA … RSPO - PLANTA"? ¿Cuántos departamentos y acciones en total?
5. ¿Umbral "por vencer": 7 días para todos?
6. ¿Una acción completada tarde cuenta como cumplida?
7. ¿Servidor propio o nube? ¿Correo corporativo (SMTP / Microsoft 365 / Google)?
8. ¿País de la planta? (define la ley de datos personales y la zona horaria).
9. ¿Cuánto tiempo hay que conservar las evidencias? ¿Tamaño típico (fotos, PDF)?
10. ¿Quién paga y administra el hosting después de la entrega? ¿Soporte mensual?

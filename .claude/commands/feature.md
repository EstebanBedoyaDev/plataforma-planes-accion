---
description: Implementa una historia de usuario con plan, tests primero y revisión de dominio
argument-hint: <historia de usuario>
---
Historia: $ARGUMENTS

1. Lee CLAUDE.md y docs/reglas-negocio.md. Si la historia contradice una regla, detente y pregunta.
2. Propón un plan corto: archivos a tocar, cambios de modelo/migración, endpoints, permisos afectados.
   Espera aprobación si toca modelo, permisos o importador.
3. Escribe primero los tests (casos límite de fechas y transiciones incluidos) y verifica que fallan.
4. Implementa lo mínimo para pasarlos. Toda escritura debe registrar en audit_log.
5. Ejecuta `make test` y `make lint`. Corrige hasta que estén limpios.
6. Pide revisión al subagente domain-reviewer y aplica lo que sea correcto.
7. Resume: qué cambió, cómo probarlo en la demo, qué quedó pendiente.

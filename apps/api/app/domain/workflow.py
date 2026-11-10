"""Máquina de estados del flujo de una acción.

responsable: pendiente -> en_progreso -> en_revision (al subir evidencia)
coordinador de planta: en_revision -> completada (aprueba) | en_progreso (rechaza)
coordinador de planta: cualquier estado abierto -> cancelada; reabre y reactiva (con motivo)
Nadie hace esas transiciones sobre su propia acción, y quien subió evidencia de la acción no la aprueba, no la
rechaza ni la cancela mientras tenga evidencia pendiente (cancelar la rechazaría).
Las transiciones no reservadas no comprueban quién las hace: el servicio de acciones (`actions.transition`)
valida que el actor sea el responsable. `available_targets` (lo que la UI ofrece) aplica esa misma regla y
`check_transition`, así no hay una segunda copia de las reglas.
"""

from __future__ import annotations

from .condition import Status

ALLOWED: dict[Status, set[Status]] = {
    Status.PENDIENTE: {Status.EN_PROGRESO, Status.EN_REVISION, Status.CANCELADA},
    Status.EN_PROGRESO: {Status.EN_REVISION, Status.PENDIENTE, Status.CANCELADA},
    Status.EN_REVISION: {Status.COMPLETADA, Status.EN_PROGRESO, Status.CANCELADA},
    Status.COMPLETADA: {Status.EN_PROGRESO},  # reapertura (solo coordinador de planta, con motivo)
    Status.CANCELADA: {Status.PENDIENTE},  # reactivación (solo coordinador de planta, con motivo)
}

# Transiciones reservadas al coordinador de planta (aprobar, rechazar, reabrir, reactivar, cancelar).
PLANT_COORDINATOR_ONLY: set[tuple[Status, Status]] = {
    (Status.EN_REVISION, Status.COMPLETADA),
    (Status.EN_REVISION, Status.EN_PROGRESO),
    (Status.COMPLETADA, Status.EN_PROGRESO),
    (Status.CANCELADA, Status.PENDIENTE),
    *((s, Status.CANCELADA) for s in (Status.PENDIENTE, Status.EN_PROGRESO, Status.EN_REVISION)),
}

# Aprobar y rechazar evidencia: no las hace quien subió cualquier evidencia de la acción.
REVIEW: set[tuple[Status, Status]] = {
    (Status.EN_REVISION, Status.COMPLETADA),
    (Status.EN_REVISION, Status.EN_PROGRESO),
}

# Transiciones que exigen un comentario (queda en el historial).
REQUIRES_COMMENT: set[tuple[Status, Status]] = {
    (Status.EN_REVISION, Status.EN_PROGRESO),  # rechazo de evidencia
    (Status.CANCELADA, Status.PENDIENTE),  # reactivación
    (Status.COMPLETADA, Status.EN_PROGRESO),
    *((s, Status.CANCELADA) for s in (Status.PENDIENTE, Status.EN_PROGRESO, Status.EN_REVISION)),
}


class TransitionError(ValueError):
    """La transición no es válida (no permitida, falta evidencia o comentario): 422 en la API."""


class TransitionForbidden(TransitionError):
    """El actor no puede hacer esta transición (rol, acción propia, subió evidencia): 403 en la API."""


def check_transition(
    current: Status,
    target: Status,
    *,
    is_plant_coordinator: bool,
    has_pending_evidence: bool,
    comment: str | None,
    actor_is_responsible: bool,  # obligatorio: nadie gestiona su propia acción
    actor_uploaded_any_evidence: bool,  # obligatorio: en cualquier ciclo, incluidas las rechazadas
) -> None:
    if target not in ALLOWED[current]:
        raise TransitionError(f"Transición no permitida: {current} -> {target}")
    reserved = (current, target) in PLANT_COORDINATOR_ONLY
    if reserved and not is_plant_coordinator:
        raise TransitionForbidden("Solo un coordinador de planta puede hacer esta transición")
    if reserved and actor_is_responsible:
        raise TransitionForbidden("Nadie puede aprobar, rechazar, cancelar, reabrir ni reactivar su propia acción")
    # Cancelar con evidencia pendiente la rechaza (app/services/actions.py): cuenta como revisión.
    reviews_evidence = (current, target) in REVIEW or (target == Status.CANCELADA and has_pending_evidence)
    if reviews_evidence and actor_uploaded_any_evidence:
        raise TransitionForbidden(
            "Quien subió evidencia de esta acción no puede aprobarla, rechazarla ni cancelarla con evidencia pendiente"
        )
    if target == Status.EN_REVISION and not has_pending_evidence:
        raise TransitionError("Para enviar a revisión hay que adjuntar al menos una evidencia")
    if (current, target) in REQUIRES_COMMENT and not (comment and comment.strip()):
        raise TransitionError("Esta transición requiere un comentario")


def requires_comment(current: Status, target: Status) -> bool:
    return (current, target) in REQUIRES_COMMENT


def available_targets(
    current: Status,
    *,
    is_plant_coordinator: bool,
    has_responsible: bool,
    actor_is_responsible: bool,
    has_pending_evidence: bool,
    actor_uploaded_any_evidence: bool,
) -> list[Status]:
    """Destinos que el actor puede elegir ahora (en el orden de `Status`), sin contar el comentario: la UI lo pide
    cuando `requires_comment`. Las no reservadas, solo el responsable actual (como `actions.transition`). No mira
    el estado del plan: eso lo decide el servicio."""
    out: list[Status] = []
    for target in Status:
        if target not in ALLOWED[current]:
            continue
        if (current, target) not in PLANT_COORDINATOR_ONLY and not (has_responsible and actor_is_responsible):
            continue
        try:
            check_transition(
                current,
                target,
                is_plant_coordinator=is_plant_coordinator,
                has_pending_evidence=has_pending_evidence,
                comment="(comentario)",  # se exige aparte, al confirmar
                actor_is_responsible=actor_is_responsible,
                actor_uploaded_any_evidence=actor_uploaded_any_evidence,
            )
        except TransitionError:  # incluye TransitionForbidden
            continue
        out.append(target)
    return out

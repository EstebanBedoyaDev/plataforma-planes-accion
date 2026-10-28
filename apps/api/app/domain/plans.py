"""Estados del plan (docs/reglas-negocio.md §2.3). Puro, sin BD.

borrador -> activo -> cerrado, y cerrado -> activo (reapertura, con motivo). Nada vuelve a borrador.
Cerrar exige que todas las acciones estén completadas o canceladas: lo comprueba el servicio con bloqueo.
"""

from __future__ import annotations

from enum import StrEnum

from .condition import Status


class PlanStatus(StrEnum):
    BORRADOR = "borrador"
    ACTIVO = "activo"
    CERRADO = "cerrado"


ALLOWED: set[tuple[PlanStatus, PlanStatus]] = {
    (PlanStatus.BORRADOR, PlanStatus.ACTIVO),
    (PlanStatus.ACTIVO, PlanStatus.CERRADO),
    (PlanStatus.CERRADO, PlanStatus.ACTIVO),  # reapertura
}

# Acciones abiertas: impiden cerrar el plan, desactivar el departamento o quitarle a alguien su responsabilidad.
OPEN_ACTION_STATUSES = (Status.PENDIENTE, Status.EN_PROGRESO, Status.EN_REVISION)


class PlanTransitionError(Exception):
    pass


def check_plan_transition(current: PlanStatus, target: PlanStatus) -> None:
    if (current, target) not in ALLOWED:
        raise PlanTransitionError(f"Un plan no puede pasar de {current.value} a {target.value}")


def requires_reason(current: PlanStatus, target: PlanStatus) -> bool:
    return (current, target) == (PlanStatus.CERRADO, PlanStatus.ACTIVO)

"""Calendario de fechas límite (fase 6, docs/reglas-negocio.md §10). Solo lectura: no registra en audit_log.

Una entrada por acción de planes **activos** de los departamentos que el actor ve (misma visibilidad que Planes:
`can_view_department`; el admin, como el Aprobador, ve todos). La condición se calcula con el `today` que entrega el
router (`plant_today_dep`) y nunca se guarda.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.domain.dates import calendar_range_problem, month_of
from app.models import Action, Plan, User
from app.services import indicators
from app.services.actions import in_visible_active_plans
from app.services.errors import Invalid
from app.services.indicators import Timing


@dataclass(frozen=True)
class Entry:
    action: Action
    timing: Timing


def resolve_range(desde: date | None, hasta: date | None, today: date) -> tuple[date, date]:
    """Los dos extremos juntos, o ninguno (el mes de hoy en la planta). Tope de 12 meses."""
    if desde is None and hasta is None:
        return month_of(today)
    if desde is None or hasta is None:
        raise Invalid("Indica la fecha inicial y la final, o ninguna")
    if problem := calendar_range_problem(desde, hasta):
        raise Invalid(problem)
    return desde, hasta


def entries(
    db: Session,
    actor: User,
    *,
    desde: date,
    hasta: date,
    today: date,
    department_id: int | None = None,
    only_mine: bool = False,
) -> list[Entry]:
    """Ordenadas por fecha límite, plan y N°. Los filtros nunca amplían lo que el actor puede ver."""
    where = [Action.due_date >= desde, Action.due_date <= hasta]
    if department_id is not None:
        where.append(Plan.department_id == department_id)
    if only_mine:
        where.append(Action.responsible_id == actor.id)
    return [Entry(a, indicators.timing(a, today)) for a in in_visible_active_plans(db, actor, *where)]

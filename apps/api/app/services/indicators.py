"""Condición e indicadores calculados (docs/reglas-negocio.md §3 y §4).

Nunca se guardan (regla 1 de CLAUDE.md): se calculan en cada respuesta con el `today` que entrega el router
(`plant_today_dep`) y el umbral de "por vencer" del departamento del plan (`departments.warn_days`).
Solo lectura: no escribe nada, así que no registra en audit_log.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain import permissions as p
from app.domain.condition import (
    ActionDates,
    Compliance,
    Condition,
    Status,
    compute_compliance,
    compute_condition,
    days_remaining,
    expected_progress,
    sum_compliance,
)
from app.domain.departments import INDICATOR_KINDS
from app.domain.plans import PlanStatus
from app.models import Action, Department, Plan, User
from app.services.actors import actor_of

CLOSED = (Status.COMPLETADA, Status.CANCELADA)
_DATE_COLUMNS = (Action.status, Action.start_date, Action.due_date, Action.completed_at, Action.submitted_at)


def _dates(status: str, start: date | None, due: date, completed: date | None, submitted: date | None) -> ActionDates:
    return ActionDates(Status(status), start, due, completed_at=completed, submitted_at=submitted)


def dates_of(a: Action) -> ActionDates:
    return _dates(a.status, a.start_date, a.due_date, a.completed_at, a.submitted_at)


@dataclass(frozen=True)
class Timing:
    condicion: Condition
    dias_restantes: int | None  # negativo = días de atraso; None si está cerrada
    avance_esperado: float | None  # 0..1, columna K del Excel; None si está cerrada


def timing(a: Action, today: date) -> Timing:
    """Condición de una acción con el umbral del departamento de su plan."""
    dates = dates_of(a)
    closed = dates.status in CLOSED
    return Timing(
        condicion=compute_condition(dates, today, a.plan.department.warn_days),
        dias_restantes=days_remaining(dates, today),
        avance_esperado=None if closed else expected_progress(dates, today),
    )


def for_plan(plan: Plan, today: date) -> Compliance:
    """Con las acciones ya cargadas del plan (detalle)."""
    return compute_compliance([dates_of(a) for a in plan.actions], today, plan.department.warn_days)


def for_plans(db: Session, plans: Sequence[Plan], today: date) -> dict[int, Compliance]:
    """Una sola consulta para todos los planes (lista). Los planes deben traer su departamento cargado."""
    if not plans:
        return {}
    grouped: dict[int, list[ActionDates]] = defaultdict(list)
    for plan_id, *cols in db.execute(
        select(Action.plan_id, *_DATE_COLUMNS).where(Action.plan_id.in_([x.id for x in plans]))
    ):
        grouped[plan_id].append(_dates(*cols))
    return {x.id: compute_compliance(grouped[x.id], today, x.department.warn_days) for x in plans}


@dataclass(frozen=True)
class DepartmentIndicators:
    department: Department
    active_plans: int
    compliance: Compliance


def for_departments(db: Session, actor: User, today: date) -> tuple[list[DepartmentIndicators], Compliance | None]:
    """Departamentos activos que el actor puede ver, con las acciones de sus planes **activos** (§4). Sin los de
    compromisos de contratistas (`INDICATOR_KINDS`, §11.10).

    El total de planta (suma de contadores, cada departamento con su umbral) solo para quien ve todos los
    departamentos (`can_view_all_departments`); para los demás, None.
    """
    a = actor_of(actor)
    departments = [
        d
        for d in db.scalars(
            select(Department)
            .where(Department.active.is_(True), Department.kind.in_([k.value for k in INDICATOR_KINDS]))
            .order_by(Department.code)
        )
        if p.can_view_department(a, d.id)
    ]
    ids = [d.id for d in departments]
    plans_count: dict[int, int] = {}
    grouped: dict[int, list[ActionDates]] = defaultdict(list)
    if ids:
        active = (Plan.status == PlanStatus.ACTIVO, Plan.department_id.in_(ids))
        count_query = select(Plan.department_id, func.count(Plan.id)).where(*active).group_by(Plan.department_id)
        plans_count = dict(db.execute(count_query).all())
        for department_id, *cols in db.execute(
            select(Plan.department_id, *_DATE_COLUMNS).join(Plan, Plan.id == Action.plan_id).where(*active)
        ):
            grouped[department_id].append(_dates(*cols))
    rows = [
        DepartmentIndicators(d, plans_count.get(d.id, 0), compute_compliance(grouped[d.id], today, d.warn_days))
        for d in departments
    ]
    plant = sum_compliance(r.compliance for r in rows) if p.can_view_all_departments(a) else None
    return rows, plant

"""Tableros (fase 8, docs/reglas-negocio.md §4): agregados por plan, por departamento y de planta.

Solo lectura (no escribe nada, así que no registra en audit_log). Misma visibilidad que los indicadores
(`app/services/indicators.py`): el plan, con `plans.get` (404 si no se ve); el departamento, con
`can_view_department`; la planta, solo para quien ve todos los departamentos (`can_view_all_departments`). Los totales
de departamento y de planta usan solo planes **activos**. Los filtros se aplican después de la visibilidad: nunca la
amplían. "Hoy" lo pasa el router (`plant_today_dep`); la condición nunca se guarda.

Fase 8b: sin departamento, el alcance es todo lo que el actor ve (la planta para quien ve todos los departamentos;
si no, sus departamentos); el filtro "Área" (`Filters.scopes`) solo reduce y pedir un departamento que no ve es 404.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.domain import dashboard as dash
from app.domain import permissions as p
from app.domain.condition import DEFAULT_WARN_DAYS, Compliance
from app.domain.departments import INDICATOR_KINDS
from app.domain.plans import PlanStatus
from app.models import Action, Department, Plan, User
from app.services import plans as plans_svc
from app.services.actors import actor_of
from app.services.errors import Forbidden, NotFound
from app.services.indicators import dates_of

MAX_LISTED = 50  # acciones del grupo elegido en el tablero de departamento o planta


def row_of(a: Action, warn_days: int, department_id: int | None = None) -> dash.Row:
    return dash.Row(
        dates=dates_of(a),
        original_due_date=a.original_due_date,
        warn_days=warn_days,
        priority=a.priority,
        category=a.category,
        district=a.district,
        farm=a.farm,
        area=a.area,
        department_id=department_id,
    )


def _options(rows: Sequence[dash.Row]) -> dict[str, list[str]]:
    """Valores de los filtros (de lo que el actor ve, antes de filtrar)."""
    return {f: sorted({v for r in rows if (v := getattr(r, f))}) for f in ("district", "farm", "category", "area")}


def _series_bounds(rows: Sequence[dash.Row], start: date | None, end: date | None, today: date) -> tuple[date, date]:
    dues = [r.original_due_date for r in rows]
    first = start or min(dues, default=today)
    last = end or max(dues, default=today)
    return first, max(first, last)


# ---------- por plan ----------


@dataclass(frozen=True)
class PlanDashboard:
    plan: Plan
    summary: dash.Summary
    countdown: dash.Countdown | None
    options: dict[str, list[str]]


def for_plan(db: Session, actor: User, plan_id: int, *, today: date, filters: dash.Filters) -> PlanDashboard:
    plan = plans_svc.get(db, actor, plan_id)
    warn = plan.department.warn_days
    rows = [row_of(a, warn) for a in plan.actions]
    target = dash.plan_target(plan.end_date, rows)
    shown = [r for r in rows if filters.match(r, today)]
    start, end = _series_bounds(rows, plan.start_date, target, today)
    return PlanDashboard(
        plan=plan,
        summary=dash.summarize(shown, today=today, series_start=start, series_end=end),
        countdown=dash.countdown(target, today, warn, start=plan.start_date, plan_id=plan.id, plan_title=plan.title),
        options=_options(rows),
    )


# ---------- por departamento y de planta ----------


@dataclass(frozen=True)
class DepartmentRow:
    department: Department
    active_plans: int
    compliance: Compliance
    countdown: dash.Countdown | None


@dataclass(frozen=True)
class ListedAction:
    action: Action
    condition: str


@dataclass(frozen=True)
class ScopeOption:
    department: Department
    areas: list[str]


SCOPE_PLANT, SCOPE_DEPARTMENTS, SCOPE_DEPARTMENT = "planta", "departamentos", "departamento"


@dataclass(frozen=True)
class ScopeDashboard:
    department: Department | None  # None = planta o los departamentos del actor
    scope: str  # SCOPE_*
    summary: dash.Summary
    countdown: dash.Countdown | None
    rows: list[DepartmentRow]
    options: dict[str, list[str]]
    scope_options: list[ScopeOption]  # cada departamento visible con sus áreas (filtro "Área")
    actions: list[ListedAction]
    actions_total: int


def _departments(
    db: Session, actor: User, department_id: int | None, kind: str | None = None
) -> tuple[Department | None, str, list[Department]]:
    """`kind` (tablero de áreas o de infraestructura, §4.1) solo reduce: sin departamentos de ese tipo, vacío."""
    a = actor_of(actor)
    if department_id is None:
        query = select(Department).where(Department.active.is_(True)).order_by(Department.code)
        if p.can_view_all_departments(a):
            depts = list(db.scalars(query).all())
            scope = SCOPE_PLANT
        else:
            depts = [d for d in db.scalars(query).all() if p.can_view_department(a, d.id)]
            if not depts:
                raise Forbidden("No tienes departamentos para ver en el tablero")
            scope = SCOPE_DEPARTMENTS
        # Sin tipo (alcance), solo los que cuentan en indicadores: nunca los compromisos de contratistas (§11.10)
        return None, scope, [d for d in depts if (d.kind == kind if kind is not None else d.kind in INDICATOR_KINDS)]
    dept = db.get(Department, department_id)
    if dept is None or not dept.active or not p.can_view_department(a, dept.id):
        raise NotFound("Departamento no encontrado")
    return dept, SCOPE_DEPARTMENT, [dept] if kind is None or dept.kind == kind else []


def _nearest(countdowns: Sequence[dash.Countdown | None], today: date, warn_days: int) -> dash.Countdown | None:
    """La fecha meta más próxima que aún no pasó; si todas pasaron, la más reciente (la de menos atraso). Con los
    días de aviso de quien la muestra, el inicio del plan elegido ("Día X de Y") y el plan (empate: el de menor id)."""
    targets = [c for c in countdowns if c is not None]
    upcoming = [c for c in targets if c.days >= 0]
    pid = lambda c: c.plan_id or 0  # noqa: E731
    chosen = (
        min(upcoming, key=lambda c: (c.target, pid(c)))
        if upcoming
        else max(targets, key=lambda c: (c.target, -pid(c)), default=None)
    )
    if chosen is None:
        return None
    return dash.countdown(
        chosen.target, today, warn_days, start=chosen.start, plan_id=chosen.plan_id, plan_title=chosen.plan_title
    )


def visible_kinds(db: Session, actor: User) -> set[str]:
    """Tipos de departamento (§4.1) que el actor ve: qué tableros ("Indicadores – Áreas", "– Infraestructura") ofrece
    la web. Departamentos activos con `can_view_department`."""
    a = actor_of(actor)
    depts = db.scalars(select(Department).where(Department.active.is_(True))).all()
    return {d.kind for d in depts if p.can_view_department(a, d.id)}


def scope_plans(
    db: Session, actor: User, *, department_id: int | None, filters: dash.Filters, kind: str | None = None
) -> tuple[Department | None, str, list[Department], set[int], list[Plan]]:
    """Alcance de un tablero de departamento o planta: departamento pedido (o None), alcance, departamentos visibles,
    ids de los elegidos por el filtro "Área" y planes **activos** de los visibles (con sus acciones). Lo comparten el
    tablero y su evolución (§4.2)."""
    dept, scope, depts = _departments(db, actor, department_id, kind)
    by_id = {d.id: d for d in depts}
    if filters.scopes is not None and any(d not in by_id for d, _ in filters.scopes):
        raise NotFound("Departamento no encontrado")  # el filtro nunca amplía la visibilidad
    chosen = {d for d, _ in filters.scopes} if filters.scopes else set(by_id)
    plans = (
        db.scalars(
            select(Plan)
            .where(Plan.status == PlanStatus.ACTIVO, Plan.department_id.in_(list(by_id)))
            .options(joinedload(Plan.actions).joinedload(Action.responsible))
            .order_by(Plan.id)
        )
        .unique()
        .all()
        if by_id
        else []
    )
    return dept, scope, depts, chosen, list(plans)


def for_scope(
    db: Session,
    actor: User,
    *,
    department_id: int | None,
    today: date,
    filters: dash.Filters,
    kind: str | None = None,
) -> ScopeDashboard:
    dept, scope, depts, chosen, plans = scope_plans(db, actor, department_id=department_id, filters=filters, kind=kind)
    by_id = {d.id: d for d in depts}
    plan_rows: dict[int, list[tuple[Action, dash.Row]]] = {}
    plan_targets: dict[int, dash.Countdown | None] = {}
    for plan in plans:
        warn = by_id[plan.department_id].warn_days
        pairs = [(a, row_of(a, warn, plan.department_id)) for a in plan.actions]
        plan_rows[plan.id] = pairs
        target = dash.plan_target(plan.end_date, [r for _, r in pairs])
        plan_targets[plan.id] = dash.countdown(
            target, today, warn, start=plan.start_date, plan_id=plan.id, plan_title=plan.title
        )

    all_rows = [r for pairs in plan_rows.values() for _, r in pairs]
    shown = [(a, r) for pairs in plan_rows.values() for a, r in pairs if filters.match(r, today)]
    per_dept: dict[int, list[dash.Row]] = defaultdict(list)
    plans_per_dept: dict[int, list[int]] = defaultdict(list)
    for plan in plans:
        plans_per_dept[plan.department_id].append(plan.id)
    for a, r in shown:
        per_dept[a.plan.department_id].append(r)

    def dept_countdown(d: Department) -> dash.Countdown | None:
        return _nearest([plan_targets[pid] for pid in plans_per_dept[d.id]], today, d.warn_days)

    dept_rows = [
        DepartmentRow(d, len(plans_per_dept[d.id]), dash.compliance_of(per_dept[d.id], today), dept_countdown(d))
        for d in depts
        if d.id in chosen
    ]
    only = [by_id[d] for d in chosen]
    warn = only[0].warn_days if len(only) == 1 else DEFAULT_WARN_DAYS
    areas: dict[int, set[str]] = defaultdict(set)
    for pairs in plan_rows.values():
        for _, r in pairs:
            if r.area and r.department_id is not None:
                areas[r.department_id].add(r.area)
    # Eje de la curva: solo los planes de los departamentos elegidos (el filtro "Área" nunca amplía)
    chosen_plans = [pl for pl in plans if pl.department_id in chosen]
    first_start = min((pl.start_date for pl in chosen_plans), default=None)
    last_target = max((c.target for pl in chosen_plans if (c := plan_targets[pl.id]) is not None), default=None)
    chosen_rows = [r for pl in chosen_plans for _, r in plan_rows[pl.id]]
    start, end = _series_bounds(chosen_rows, first_start, last_target, today)
    listed = sorted(shown, key=lambda x: (x[0].due_date, x[0].plan_id, x[0].seq))
    return ScopeDashboard(
        department=dept,
        scope=scope,
        summary=dash.summarize([r for _, r in shown], today=today, series_start=start, series_end=end),
        countdown=_nearest([plan_targets[pl.id] for pl in chosen_plans], today, warn),
        rows=dept_rows,
        options=_options(all_rows),
        scope_options=[ScopeOption(d, sorted(areas[d.id])) for d in depts],
        actions=[ListedAction(a, r.condition(today).value) for a, r in listed[:MAX_LISTED]],
        actions_total=len(listed),
    )

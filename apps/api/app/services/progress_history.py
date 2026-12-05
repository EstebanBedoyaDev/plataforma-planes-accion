"""Evolución del cumplimiento (decisión del cliente, 2026-12-05; docs/reglas-negocio.md §4.2).

Fotos (`take`, desde el job `python -m app.cli.alerts`, dentro de su cerrojo):
- Una foto por acción y día de la planta, al **cierre** del día: el estado actual rebobinado con los cambios de
  `audit_log` posteriores (`progress_history.rewind`). Las fotos llegan hasta ayer; hoy se calcula en vivo.
- Días pendientes = desde el siguiente al último `snapshot_runs.snapshot_for` hasta ayer. Sin días pendientes, sale
  tras una sola consulta (el job corre cada 15 minutos). La primera vez empieza en la creación más antigua
  (reconstrucción), pero un plan cuya historia no reproduce su estado actual (`consistent`) solo recibe la foto de
  ayer: su evolución empieza en el despliegue.
- Filas, marcadores de día y una entrada de `audit_log` (`snapshot_run`/`run`, sin usuario, solo conteos e ids) en
  UNA transacción: si falla, no queda nada y la siguiente ejecución lo reintenta; `snapshot_for` único impide que
  dos ejecuciones escriban el mismo día.

Lectura (`for_plan`, `for_scope`): misma visibilidad que los tableros y solo sus filtros de datos (departamento/área,
distrito, finca, categoría, prioridad); estado y condición no se aplican a la evolución (ajuste del cliente). Solo
lectura: sin audit_log.
"""

import logging
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import plant_date, utcnow
from app.domain import dashboard as dash
from app.domain import progress_history as h
from app.models import Action, ActionSnapshot, AuditLog, SnapshotRun, User
from app.services import audit, dashboards
from app.services import plans as plans_svc

log = logging.getLogger("app.alerts")
EVENTS = ("create", "import", "update", "progress", "transition")


@dataclass
class SnapshotResult:
    days: int = 0
    rows: int = 0
    reconstructed_plans: int = 0  # solo la primera vez: planes con la historia reconstruida desde audit_log
    skipped_plans: list[int] = field(default_factory=list)  # su historia no se reproduce: empiezan en ayer


def _state(x: Action | ActionSnapshot) -> h.ActionState:
    return h.ActionState(status=x.status, progress_pct=x.progress_pct, start_date=x.start_date, due_date=x.due_date)


def _changes(db: Session) -> dict[int, list[h.Change]]:
    rows = db.execute(
        select(AuditLog.entity_id, AuditLog.at, AuditLog.event, AuditLog.diff)
        .where(AuditLog.entity == "action", AuditLog.event.in_(EVENTS))
        .order_by(AuditLog.id)
    ).all()
    out: dict[int, list[h.Change]] = defaultdict(list)
    for action_id, at, event, diff in rows:
        if (c := h.change_from_diff(plant_date(at), event, diff)) is not None:
            out[action_id].append(c)
    return out


def take(db: Session, *, today: date, now: datetime, simulate: bool = False) -> SnapshotResult:
    """Fotos de los días pendientes hasta ayer (`today` = día de la planta, inyectado)."""
    result = SnapshotResult()
    yesterday = today - timedelta(days=1)
    last = db.scalar(select(func.max(SnapshotRun.snapshot_for)))
    if last is not None and last >= yesterday:
        return result

    actions = list(db.scalars(select(Action).order_by(Action.id)))
    if not actions:
        return result
    changes = _changes(db)
    first_run = last is None
    if first_run:
        creations = [c.day for cs in changes.values() for c in cs if c.creation]
        start = min(min(creations, default=yesterday), yesterday)
    else:
        start = last + timedelta(days=1)

    from_day: dict[int, date] = {}  # acciones de planes sin historia fiable: solo desde ayer
    if first_run:
        by_plan: dict[int, list[Action]] = defaultdict(list)
        for a in actions:
            by_plan[a.plan_id].append(a)
        for plan_id, members in sorted(by_plan.items()):
            if all(h.consistent(_state(a), changes.get(a.id, [])) for a in members):
                result.reconstructed_plans += 1
            else:
                result.skipped_plans.append(plan_id)
                from_day.update((a.id, yesterday) for a in members)

    rows: list[dict] = []
    days: list[tuple[date, int]] = []
    current = {a.id: _state(a) for a in actions}
    change_days = {aid: [c.day for c in cs] for aid, cs in changes.items()}
    d = start
    while d <= yesterday:
        n = 0
        for a in actions:
            if d < from_day.get(a.id, d):
                continue
            cs = changes.get(a.id, [])
            s = h.rewind(current[a.id], cs[bisect_right(change_days.get(a.id, []), d) :])
            if s is None:
                continue
            rows.append(
                {
                    "day": d,
                    "action_id": a.id,
                    "status": s.status,
                    "progress_pct": s.progress_pct,
                    "start_date": s.start_date,
                    "due_date": s.due_date,
                }
            )
            n += 1
        days.append((d, n))
        d += timedelta(days=1)
    result.days, result.rows = len(days), len(rows)
    if simulate or not days:
        db.rollback()
        return result

    try:
        if rows:
            db.execute(insert(ActionSnapshot), rows)
        runs = [
            SnapshotRun(started_at=now, snapshot_for=day, actions=n, reconstructed=first_run and day < yesterday)
            for day, n in days
        ]
        db.add_all(runs)
        db.flush()
        for r in runs:
            r.finished_at = utcnow()
        audit.record(
            db,
            entity="snapshot_run",
            entity_id=runs[-1].id,
            event="run",
            user_id=None,
            diff={
                "desde": days[0][0].isoformat(),
                "hasta": days[-1][0].isoformat(),
                "dias": result.days,
                "filas": result.rows,
                "planes_reconstruidos": result.reconstructed_plans,
                "planes_sin_reconstruir": result.skipped_plans,
            },
        )
        db.commit()
    except IntegrityError:  # otra ejecución tomó las mismas fotos a la vez: nada de esta queda escrito
        db.rollback()
        log.warning("fotos del día omitidas: otra ejecución las confirmó antes")
        return SnapshotResult()
    return result


# ---------- lectura: evolución de un tablero ----------


@dataclass(frozen=True)
class Evolution:
    plan_start: date | None  # para "Día N del plan"
    complete: bool  # False: alguna acción no tiene fotos desde su creación y la serie empieza más tarde
    points: list[h.Point]


def data_filters(filters: dash.Filters) -> dash.Filters:
    """Filtros que se aplican a la evolución: los de datos. Estado y condición no (con «Completadas» la línea
    subiría a 100 %; ajuste del cliente, 2026-12-05)."""
    return replace(filters, status=None, condition=None)


def _evolution(db: Session, actions: Sequence[Action], *, today: date, plan_start: date | None) -> Evolution:
    ids = [a.id for a in actions]
    by_day: dict[date, list[h.ActionState]] = defaultdict(list)
    first_photo: dict[int, date] = {}
    created: dict[int, date] = {}
    if ids:
        snaps = db.scalars(
            select(ActionSnapshot).where(ActionSnapshot.action_id.in_(ids), ActionSnapshot.day < today)
        ).all()
        for s in snaps:
            by_day[s.day].append(_state(s))
            first_photo[s.action_id] = min(s.day, first_photo.get(s.action_id, s.day))
        created = {
            aid: plant_date(at)
            for aid, at in db.execute(
                select(AuditLog.entity_id, func.min(AuditLog.at))
                .where(
                    AuditLog.entity == "action",
                    AuditLog.event.in_(h.CREATION_EVENTS),
                    AuditLog.entity_id.in_(ids),
                )
                .group_by(AuditLog.entity_id)
            ).all()
        }
    # Una acción sin fotos desde su creación (su plan no se reconstruyó) hace que la serie empiece en su primera foto:
    # todos los puntos usan el mismo conjunto de acciones. Sin ninguna foto, solo si ya le tocaba: creada en o antes
    # del último día fotografiado (una creada después, p. ej. ayer antes de que corra el job, aún no la necesita).
    last = db.scalar(select(func.max(SnapshotRun.snapshot_for))) if ids else None
    partial: list[date] = []
    for aid in ids:
        c, fp = created.get(aid), first_photo.get(aid)
        if fp is not None:
            if c is None or c < fp:
                partial.append(fp)
        elif last is None or c is None or c <= last:
            partial.append(today)
    since = max(partial, default=None)
    points = h.series(by_day, [_state(a) for a in actions], today=today, since=since, plan_start=plan_start)
    return Evolution(plan_start=plan_start, complete=not partial, points=points)


def for_plan(db: Session, actor: User, plan_id: int, *, today: date, filters: dash.Filters) -> Evolution:
    plan = plans_svc.get(db, actor, plan_id)  # 404 si no se ve
    fl, warn = data_filters(filters), plan.department.warn_days
    actions = [a for a in plan.actions if fl.match(dashboards.row_of(a, warn), today)]
    return _evolution(db, actions, today=today, plan_start=plan.start_date)


def for_scope(
    db: Session, actor: User, *, department_id: int | None, today: date, filters: dash.Filters, kind: str | None = None
) -> Evolution:
    fl = data_filters(filters)
    _, _, depts, chosen, plans = dashboards.scope_plans(db, actor, department_id=department_id, filters=fl, kind=kind)
    warn = {d.id: d.warn_days for d in depts}
    actions = [
        a
        for pl in plans
        for a in pl.actions
        if fl.match(dashboards.row_of(a, warn[pl.department_id], pl.department_id), today)
    ]
    start = min((pl.start_date for pl in plans if pl.department_id in chosen), default=None)
    return _evolution(db, actions, today=today, plan_start=start)

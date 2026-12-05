"""Evolución del cumplimiento (decisión del cliente, 2026-12-05; docs/reglas-negocio.md §4.2). Puro: sin BD ni reloj.

- Una foto por acción y día guarda lo que registra una persona (estado, % de avance y fechas), nunca la condición
  (regla 1 de CLAUDE.md). La foto del día D es el estado al cierre de D: el actual "rebobinado" con los cambios de
  `audit_log` posteriores a D (`rewind`).
- Los días anteriores a la primera foto se reconstruyen igual, solo si la historia de `audit_log` reproduce el estado
  actual (`consistent`): cada "antes" coincide con lo que había y el resultado final con la fila de hoy.
- Las tres series de un día (`day_point`) usan las mismas reglas que los indicadores: completadas / total sin
  canceladas, `real_progress` (completada = 100 %, abierta 0–99 %) y `expected_progress` con las fechas de ese día.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date

from .condition import ActionDates, Status, expected_progress, real_progress

TRACKED = ("status", "progress_pct", "start_date", "due_date")
CREATION_EVENTS = frozenset({"create", "import"})
MAX_DAYS = 730  # como la curva semanal: hasta dos años, siempre con hoy


@dataclass(frozen=True)
class ActionState:
    status: Status
    progress_pct: int | None
    start_date: date | None
    due_date: date


@dataclass(frozen=True)
class Change:
    """Cambio de una acción en `audit_log`, ya en día de la planta, solo con los campos que sigue la evolución."""

    day: date
    event: str
    fields: Mapping[str, tuple[object, object]]  # campo -> (antes, después)

    @property
    def creation(self) -> bool:
        return self.event in CREATION_EVENTS


def _parse(field: str, value: object) -> object:
    if value is None:
        return None
    if field == "status":
        return Status(value)
    if field in ("start_date", "due_date"):
        return date.fromisoformat(value) if isinstance(value, str) else value
    return value


def change_from_diff(day: date, event: str, diff: Mapping[str, object] | None) -> Change | None:
    """`diff` de audit_log (`{"campo": [antes, después]}`) → Change. None si no toca ningún campo seguido."""
    fields: dict[str, tuple[object, object]] = {}
    for f in TRACKED:
        pair = (diff or {}).get(f)
        if isinstance(pair, list | tuple) and len(pair) == 2:
            fields[f] = (_parse(f, pair[0]), _parse(f, pair[1]))
    if not fields and event not in CREATION_EVENTS:
        return None
    return Change(day=day, event=event, fields=fields)


def rewind(current: ActionState, changes_after: Sequence[Change]) -> ActionState | None:
    """Estado antes de `changes_after` (en orden cronológico). None si entre ellos está su creación: aún no existía."""
    s = current
    for c in reversed(changes_after):
        if c.creation:
            return None
        s = replace(s, **{f: old for f, (old, _) in c.fields.items()})
    return s


def replay(changes: Sequence[Change]) -> ActionState | None:
    """Estado tras aplicar `changes` desde la creación. None si la historia no es fiable: no empieza en la creación,
    hay otra creación o un "antes" no coincide con lo que había (alguien cambió la fila sin pasar por un servicio)."""
    if not changes or not changes[0].creation:
        return None
    first = {f: new for f, (_, new) in changes[0].fields.items()}
    if first.get("status") is None or first.get("due_date") is None:
        return None
    s = ActionState(
        status=first["status"],
        progress_pct=first.get("progress_pct"),
        start_date=first.get("start_date"),
        due_date=first["due_date"],
    )
    for c in changes[1:]:
        if c.creation or any(getattr(s, f) != old for f, (old, _) in c.fields.items()):
            return None
        s = replace(s, **{f: new for f, (_, new) in c.fields.items()})
    return s


def consistent(current: ActionState, changes: Sequence[Change]) -> bool:
    return replay(changes) == current


# ---------- series ----------


@dataclass(frozen=True)
class Point:
    day: date
    total: int  # sin canceladas
    completadas: int
    cumplimiento: float | None  # completadas / total; None sin acciones
    avance_reportado: float | None  # promedio de real_progress
    esperado: float | None  # promedio de expected_progress con las fechas de ese día
    plan_day: int | None = None  # día N del plan (el inicio es el día 1); None antes del inicio o sin inicio


def day_point(states: Iterable[ActionState], day: date) -> Point:
    live = [s for s in states if s.status != Status.CANCELADA]
    if not live:
        return Point(day, 0, 0, None, None, None)
    dates = [ActionDates(s.status, s.start_date, s.due_date, progress_pct=s.progress_pct) for s in live]
    done = sum(1 for s in live if s.status == Status.COMPLETADA)
    n = len(live)
    return Point(
        day=day,
        total=n,
        completadas=done,
        cumplimiento=done / n,
        avance_reportado=sum(real_progress(d) for d in dates) / n,
        esperado=sum(expected_progress(d, day) for d in dates) / n,
    )


def plan_day(day: date, plan_start: date | None) -> int | None:
    if plan_start is None or day < plan_start:
        return None
    return (day - plan_start).days + 1


def series(
    by_day: Mapping[date, Sequence[ActionState]],
    live: Sequence[ActionState],
    *,
    today: date,
    since: date | None,
    plan_start: date | None,
) -> list[Point]:
    """Fotos de los días anteriores a hoy (desde `since`) y el punto de hoy, calculado con el estado actual."""
    days = sorted(d for d in by_day if d < today and (since is None or d >= since))
    points = [day_point(by_day[d], d) for d in days] + [day_point(live, today)]
    return [replace(p, plan_day=plan_day(p.day, plan_start)) for p in points[-MAX_DAYS:]]

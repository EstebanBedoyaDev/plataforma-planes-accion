"""Agregados de los tableros (fase 8, docs/reglas-negocio.md §4). Puro, sin BD ni reloj: `today` lo pasa quien llama.

Todo se calcula en cada respuesta con las mismas reglas que los indicadores (`compute_condition`,
`compute_compliance`); nada se guarda (regla 1 de CLAUDE.md). Canceladas fuera de los desgloses y de la curva (§4).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .condition import ActionDates, Compliance, Condition, Status, compute_compliance, compute_condition, sum_compliance

PRIORITY_ORDER = ("alta", "media", "baja")
GROUPINGS = ("priority", "category", "district", "farm", "area")
OPTIONAL_GROUPINGS = ("category", "district", "farm", "area")  # sin grupo "sin dato" (fase 8b)
BY_PROGRESS = ("district", "farm")  # ordenados por % de avance, como el tablero de Excel del cliente
MAX_WEEKS = 104  # la curva semanal muestra como máximo dos años de semanas, siempre con la semana de hoy


@dataclass(frozen=True)
class Row:
    """Una acción, solo con lo que necesitan los tableros (sin textos)."""

    dates: ActionDates
    original_due_date: date
    warn_days: int
    priority: str = "media"
    category: str | None = None
    district: str | None = None
    farm: str | None = None
    area: str | None = None
    department_id: int | None = None

    @property
    def status(self) -> Status:
        return self.dates.status

    def condition(self, today: date) -> Condition:
        return compute_condition(self.dates, today, self.warn_days)


@dataclass(frozen=True)
class Group:
    value: str | None  # None = sin dato (solo prioridad; los agrupadores opcionales lo omiten)
    total: int
    completadas: int

    @property
    def avance(self) -> float | None:
        return self.completadas / self.total if self.total else None


@dataclass(frozen=True)
class Week:
    start: date  # lunes
    planeadas: int  # acumuladas: fecha límite original <= domingo de la semana
    cumplidas: int | None  # acumuladas: completadas hasta el domingo; None en semanas futuras


# Filtro de estado que agrupa varios: "en proceso" = en progreso o en revisión (acciones de antes de apagar las
# evidencias). Tarjeta "En proceso" del inicio (rediseño, 2026-11-29).
STATUS_GROUPS: dict[str, tuple[str, ...]] = {"en_proceso": (Status.EN_PROGRESO.value, Status.EN_REVISION.value)}


@dataclass(frozen=True)
class Countdown:
    target: date
    days: int  # negativo = la fecha ya pasó
    urgent: bool  # faltan pocos: días <= días de aviso
    start: date | None = None  # inicio del plan: "Día X de Y" y tiempo transcurrido
    day: int | None = None  # X: 0 antes del inicio; nunca más que Y
    total_days: int | None = None  # Y: del inicio a la meta, ambos días incluidos
    elapsed: float | None = None  # X / Y (0..1), redondeado a 2 decimales
    plan_id: int | None = None  # plan cuya fecha meta se muestra (enlace a su tablero)
    plan_title: str | None = None


@dataclass(frozen=True)
class Summary:
    by_status: dict[str, int]
    by_condition: dict[str, int]
    compliance: Compliance
    groups: dict[str, list[Group]]
    weekly: list[Week]


@dataclass(frozen=True)
class Filters:
    """Filtros del tablero. Se aplican sobre lo que el actor ya puede ver: nunca amplían la visibilidad.

    `scopes` (tablero de departamento o planta): unión de `(departamento, None)` = todo el departamento y
    `(departamento, área)` = esa área dentro de ese departamento. None = sin filtro de área."""

    district: str | None = None
    farm: str | None = None
    category: str | None = None
    area: str | None = None
    priority: str | None = None
    status: str | None = None
    condition: str | None = None
    scopes: frozenset[tuple[int, str | None]] | None = None

    def match(self, r: Row, today: date) -> bool:
        for field in ("district", "farm", "category", "area", "priority"):
            wanted = getattr(self, field)
            if wanted is not None and getattr(r, field) != wanted:
                return False
        if self.status is not None and r.status.value not in STATUS_GROUPS.get(self.status, (self.status,)):
            return False
        if self.scopes is not None and not any(
            dept == r.department_id and (area is None or area == r.area) for dept, area in self.scopes
        ):
            return False
        return self.condition is None or r.condition(today).value == self.condition


def compliance_of(rows: Iterable[Row], today: date) -> Compliance:
    """Como `compute_compliance`, con el umbral de cada fila (planta: varios departamentos)."""
    by_warn: dict[int, list[ActionDates]] = defaultdict(list)
    for r in rows:
        by_warn[r.warn_days].append(r.dates)
    return sum_compliance(compute_compliance(ds, today, w) for w, ds in by_warn.items())


def groups_of(rows: Sequence[Row], field: str) -> list[Group]:
    """Cantidad y completadas por valor (sin canceladas). Prioridad en su orden; distrito y finca por % de avance
    (empate: más acciones, luego nombre); categoría y área, más acciones primero. Los agrupadores opcionales omiten
    las acciones sin dato: un departamento que no usa el campo no aparece (fase 8b)."""
    totals: Counter[str | None] = Counter()
    done: Counter[str | None] = Counter()
    for r in rows:
        if r.status == Status.CANCELADA:
            continue
        key = getattr(r, field)
        if key is None and field in OPTIONAL_GROUPINGS:
            continue
        totals[key] += 1
        done[key] += r.status == Status.COMPLETADA
    if field == "priority":
        keys: list[str | None] = [k for k in PRIORITY_ORDER if k in totals]
    elif field in BY_PROGRESS:
        keys = sorted(totals, key=lambda k: (-done[k] / totals[k], -totals[k], k or ""))
    else:
        keys = sorted(totals, key=lambda k: (k is None, -totals[k], k or ""))
    return [Group(k, totals[k], done[k]) for k in keys]


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def weekly_series(rows: Sequence[Row], *, start: date, end: date, today: date) -> list[Week]:
    """Curva acumulada por semana ISO (lunes a domingo), desde la semana de `start` hasta la de `end`.

    Planeadas por `original_due_date` (línea base fija, decisión del 2026-11-25); cumplidas por `completed_at`. Una
    completada sin fecha de cierre (importada, §3) cuenta como cumplida desde la primera semana. Semanas posteriores a
    la de hoy: cumplidas = None. Canceladas fuera."""
    live = [r for r in rows if r.status != Status.CANCELADA]
    first, last = monday(start), monday(max(start, end))
    weeks = []
    w = first
    while w <= last:
        weeks.append(w)
        w += timedelta(days=7)
    if len(weeks) > MAX_WEEKS:  # ventana que termina en la meta, pero que nunca deja fuera la semana de hoy
        cut = len(weeks) - MAX_WEEKS
        today_idx = next((i for i, w in enumerate(weeks) if w == monday(today)), None)
        if today_idx is not None and today_idx < cut:
            cut = today_idx
        weeks = weeks[cut : cut + MAX_WEEKS]
    out = []
    for w in weeks:
        sunday = w + timedelta(days=6)
        planned = sum(1 for r in live if r.original_due_date <= sunday)
        done = None
        if w <= today:
            done = sum(
                1
                for r in live
                if r.status == Status.COMPLETADA and (r.dates.completed_at is None or r.dates.completed_at <= sunday)
            )
        out.append(Week(w, planned, done))
    return out


def countdown(
    target: date | None,
    today: date,
    warn_days: int,
    *,
    start: date | None = None,
    plan_id: int | None = None,
    plan_title: str | None = None,
) -> Countdown | None:
    """Días hasta la meta y, con `start` (inicio del plan), "Día X de Y": hoy es el día X contando el inicio como
    día 1; antes del inicio, 0; después de la meta, Y. Sin inicio, o con inicio posterior a la meta, sin día."""
    if target is None:
        return None
    days = (target - today).days
    plan = {"plan_id": plan_id, "plan_title": plan_title}
    if start is None or start > target:
        return Countdown(target, days, days <= warn_days, **plan)
    total = (target - start).days + 1
    day = min(max((today - start).days + 1, 0), total)
    return Countdown(target, days, days <= warn_days, start, day, total, round(day / total, 2), **plan)


def plan_target(end_date: date | None, rows: Sequence[Row]) -> date | None:
    """Meta del conteo de un plan: su fecha de finalización o, si no la tiene (planes anteriores a la fase 8), la
    fecha límite más lejana de sus acciones abiertas."""
    if end_date is not None:
        return end_date
    open_dues = [r.dates.due_date for r in rows if r.status not in (Status.COMPLETADA, Status.CANCELADA)]
    return max(open_dues, default=None)


def summarize(rows: Sequence[Row], *, today: date, series_start: date, series_end: date) -> Summary:
    by_status = Counter(r.status.value for r in rows)
    by_condition = Counter(r.condition(today).value for r in rows)
    return Summary(
        by_status=dict(by_status),
        by_condition=dict(by_condition),
        compliance=compliance_of(rows, today),
        groups={f: groups_of(rows, f) for f in GROUPINGS},
        weekly=weekly_series(rows, start=series_start, end=series_end, today=today),
    )

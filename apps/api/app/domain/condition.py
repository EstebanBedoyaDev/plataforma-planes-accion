"""Reglas de negocio puras: estado vs. condición, avance y cumplimiento.

Principio central (ver docs/reglas-negocio.md):
- `Status` lo registra una persona (flujo de trabajo).
- `Condition` se CALCULA a partir de fechas y estado. Nunca se guarda en BD.

Todo es puro (sin BD, sin reloj): `today` siempre se inyecta.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import astuple, dataclass
from datetime import date
from enum import StrEnum


class Status(StrEnum):
    PENDIENTE = "pendiente"
    EN_PROGRESO = "en_progreso"
    EN_REVISION = "en_revision"  # el responsable envió evidencia; falta aprobación
    COMPLETADA = "completada"  # evidencia aprobada por un coordinador de planta
    CANCELADA = "cancelada"


class Condition(StrEnum):
    AL_DIA = "al_dia"
    POR_VENCER = "por_vencer"
    VENCIDA = "vencida"
    EN_REVISION = "en_revision"
    CUMPLIDA = "cumplida"
    CUMPLIDA_TARDE = "cumplida_tarde"
    CANCELADA = "cancelada"


# Umbral de "por vencer" de un departamento nuevo (`departments.warn_days`, reglas-negocio §3).
DEFAULT_WARN_DAYS = 15


@dataclass(frozen=True)
class ActionDates:
    status: Status
    start_date: date | None
    due_date: date
    # Fecha en que se envió la evidencia que finalmente fue aprobada.
    # Es la fecha que cuenta para "a tiempo / tarde".
    completed_at: date | None = None
    submitted_at: date | None = None
    progress_pct: int | None = None  # avance manual opcional (0-100)


def compute_condition(a: ActionDates, today: date, warn_days: int = DEFAULT_WARN_DAYS) -> Condition:
    if a.status == Status.CANCELADA:
        return Condition.CANCELADA
    if a.status == Status.COMPLETADA:
        if a.completed_at is None or a.completed_at <= a.due_date:
            return Condition.CUMPLIDA
        return Condition.CUMPLIDA_TARDE
    if a.status == Status.EN_REVISION:
        # Si se envió a tiempo, no se castiga la demora del revisor.
        if a.submitted_at is not None and a.submitted_at <= a.due_date:
            return Condition.EN_REVISION
        if today > a.due_date:
            return Condition.VENCIDA
        return Condition.EN_REVISION
    if today > a.due_date:
        return Condition.VENCIDA
    if (a.due_date - today).days <= warn_days:
        return Condition.POR_VENCER
    return Condition.AL_DIA


def days_remaining(a: ActionDates, today: date) -> int | None:
    """Negativo = días de atraso. None si ya está cerrada."""
    if a.status in (Status.COMPLETADA, Status.CANCELADA):
        return None
    return (a.due_date - today).days


def expected_progress(a: ActionDates, today: date) -> float:
    """Avance esperado lineal (igual que la columna K del Excel), 0..1."""
    if a.start_date is None or a.due_date <= a.start_date:
        return 1.0 if today >= a.due_date else 0.0
    total = (a.due_date - a.start_date).days
    elapsed = (today - a.start_date).days
    return max(0.0, min(1.0, elapsed / total))


def real_progress(a: ActionDates) -> float:
    """Avance real, 0..1. El Excel solo tenía 0 % o 100 %; aquí se admite avance manual."""
    if a.status == Status.COMPLETADA:
        return 1.0
    if a.progress_pct is not None:
        return max(0, min(99, a.progress_pct)) / 100  # 100 % solo con evidencia aprobada
    return 0.0


@dataclass(frozen=True)
class Compliance:
    total: int  # sin canceladas
    completadas: int
    completadas_a_tiempo: int
    exigibles: int  # con fecha límite <= hoy
    exigibles_completadas: int
    vencidas: int
    por_vencer: int
    en_revision: int

    @property
    def avance_plan(self) -> float | None:
        """% del plan cerrado (completadas / total)."""
        return self.completadas / self.total if self.total else None

    @property
    def cumplimiento_a_la_fecha(self) -> float | None:
        """De lo que ya debía estar hecho, cuánto lo está. Indicador recomendado para gerencia."""
        return self.exigibles_completadas / self.exigibles if self.exigibles else None

    @property
    def oportunidad(self) -> float | None:
        """De lo completado, cuánto se cerró a tiempo."""
        return self.completadas_a_tiempo / self.completadas if self.completadas else None


def sum_compliance(items: Iterable[Compliance]) -> Compliance:
    """Suma de contadores (p. ej. total de planta: cada departamento con su propio umbral)."""
    totals = [0] * 8
    for c in items:
        for i, v in enumerate(astuple(c)):
            totals[i] += v
    return Compliance(*totals)


def compute_compliance(actions: Iterable[ActionDates], today: date, warn_days: int = DEFAULT_WARN_DAYS) -> Compliance:
    total = completadas = a_tiempo = exigibles = exig_comp = vencidas = por_vencer = en_rev = 0
    for a in actions:
        cond = compute_condition(a, today, warn_days)
        if cond == Condition.CANCELADA:
            continue
        total += 1
        done = cond in (Condition.CUMPLIDA, Condition.CUMPLIDA_TARDE)
        if done:
            completadas += 1
            # Sin fecha de cierre (p. ej. importada) no se puede afirmar que fue a tiempo.
            if cond == Condition.CUMPLIDA and a.completed_at is not None:
                a_tiempo += 1
        if a.due_date <= today:
            exigibles += 1
            if done:
                exig_comp += 1
        vencidas += cond == Condition.VENCIDA
        por_vencer += cond == Condition.POR_VENCER
        en_rev += cond == Condition.EN_REVISION
    return Compliance(total, completadas, a_tiempo, exigibles, exig_comp, vencidas, por_vencer, en_rev)

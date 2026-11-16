"""Atajos de plazo +1/+2/+3 meses (docs/reglas-negocio.md §1.1) y rango del calendario (fase 6).

Puro: `today` llega como parámetro."""

from __future__ import annotations

import calendar
from datetime import date

SHORTCUT_MONTHS = (1, 2, 3)
MAX_CALENDAR_DAYS = 366  # tope del rango del calendario (12 meses), ambos extremos incluidos


def add_months(base: date, n: int) -> date:
    """Mismo día del mes destino; si no existe, el último día de ese mes (31-ene + 1 → 28/29-feb)."""
    year, month0 = divmod(base.month - 1 + n, 12)
    year += base.year
    last_day = calendar.monthrange(year, month0 + 1)[1]
    return date(year, month0 + 1, min(base.day, last_day))


def shortcut_due_date(start_date: date | None, *, today: date, months: int) -> date:
    """Fecha límite sugerida: cuenta desde `start_date` o, si está vacía, desde hoy en la planta."""
    if months not in SHORTCUT_MONTHS:
        raise ValueError(f"Atajo de plazo no válido: +{months} meses (se permite +1, +2 o +3)")
    return add_months(start_date or today, months)


def month_of(today: date) -> tuple[date, date]:
    """Primer y último día del mes de `today` (rango por defecto del calendario)."""
    return today.replace(day=1), today.replace(day=calendar.monthrange(today.year, today.month)[1])


def calendar_range_problem(desde: date, hasta: date) -> str | None:
    """Motivo (en español) por el que el rango del calendario no es válido, o None. Ambos extremos incluidos."""
    if desde > hasta:
        return "La fecha inicial no puede ser posterior a la final"
    if (hasta - desde).days + 1 > MAX_CALENDAR_DAYS:
        return "El rango no puede superar 12 meses"
    return None

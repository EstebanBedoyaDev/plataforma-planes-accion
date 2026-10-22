"""Atajos de plazo +1/+2/+3 meses (docs/reglas-negocio.md §1.1). Puro: `today` llega como parámetro."""

from __future__ import annotations

import calendar
from datetime import date

SHORTCUT_MONTHS = (1, 2, 3)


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

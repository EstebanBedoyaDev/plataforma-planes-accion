"""Cumplimiento marcado por el aprobador (decisión del cliente, 2026-11-28; docs/reglas-negocio.md §2.2 y §3).

La fecha de cumplimiento es la que cuenta para "a tiempo / tarde" y para la oportunidad: por defecto hoy en la planta,
editable, nunca futura ni anterior al inicio del plan. La nota "Cómo se verificó" es opcional (máx. 500). Puro: `today`
se inyecta.
"""

from __future__ import annotations

from datetime import date

NOTE_MAX = 500


class CompletionError(ValueError):
    """Fecha o nota de cumplimiento no válidas: 422 en la API."""


def check_completion(completed_on: date, *, today: date, plan_start: date | None) -> None:
    if completed_on > today:
        raise CompletionError("La fecha de cumplimiento no puede ser futura")
    if plan_start is not None and completed_on < plan_start:
        raise CompletionError("La fecha de cumplimiento no puede ser anterior al inicio del plan")


def clean_note(note: str | None) -> str | None:
    if note is None or not note.strip():
        return None
    note = note.strip()
    if len(note) > NOTE_MAX:
        raise CompletionError(f"La nota admite como máximo {NOTE_MAX} caracteres")
    return note

"""Agregados puros de los tableros (fase 8): fechas fijas, nunca el reloj real."""

from datetime import date

import pytest

from app.domain import dashboard as d
from app.domain.condition import ActionDates, Status

AS_OF = date(2026, 10, 11)  # domingo


def row(status=Status.PENDIENTE, due=date(2026, 12, 15), *, original=None, completed=None, warn=15, **kw):
    dates = ActionDates(status, None, due, completed_at=completed)
    return d.Row(dates=dates, original_due_date=original or due, warn_days=warn, **kw)


# ---------- conteo regresivo ----------


@pytest.mark.parametrize(
    ("target", "warn", "days", "urgent"),
    [
        (date(2026, 10, 26), 15, 15, True),  # justo en el umbral
        (date(2026, 10, 27), 15, 16, False),
        (AS_OF, 15, 0, True),
        (date(2026, 10, 1), 15, -10, True),  # ya pasó
        (date(2026, 11, 10), 30, 30, True),  # umbral del departamento
    ],
)
def test_countdown(target, warn, days, urgent):
    c = d.countdown(target, AS_OF, warn)
    assert (c.target, c.days, c.urgent) == (target, days, urgent)


def test_countdown_without_target():
    assert d.countdown(None, AS_OF, 15) is None


def test_plan_target_uses_end_date_or_latest_open_due():
    rows = [
        row(due=date(2026, 11, 1)),
        row(Status.COMPLETADA, due=date(2027, 3, 1)),  # cerrada: no cuenta
        row(Status.CANCELADA, due=date(2027, 4, 1)),
        row(Status.EN_PROGRESO, due=date(2026, 12, 20)),
    ]
    assert d.plan_target(date(2027, 1, 22), rows) == date(2027, 1, 22)
    assert d.plan_target(None, rows) == date(2026, 12, 20)
    assert d.plan_target(None, [row(Status.COMPLETADA)]) is None


# ---------- desgloses ----------


def test_groups_by_priority_in_order_without_cancelled():
    rows = [
        row(priority="baja"),
        row(Status.COMPLETADA, priority="alta"),
        row(priority="alta"),
        row(Status.CANCELADA, priority="media"),
    ]
    got = d.groups_of(rows, "priority")
    assert [(g.value, g.total, g.completadas, g.avance) for g in got] == [("alta", 2, 1, 0.5), ("baja", 1, 0, 0.0)]


def test_groups_by_category_most_first_and_missing_last():
    rows = [row(category="Techos"), row(category=None), row(category="Letrinas"), row(category="Letrinas")]
    assert [(g.value, g.total) for g in d.groups_of(rows, "category")] == [("Letrinas", 2), ("Techos", 1), (None, 1)]


# ---------- filtros ----------


def test_filters_by_fields_and_condition():
    rows = [
        row(district="Norte", due=date(2026, 10, 1)),  # vencida
        row(district="Norte"),
        row(district="Sur", due=date(2026, 10, 1)),
    ]
    f = d.Filters(district="Norte", condition="vencida")
    assert [r for r in rows if f.match(r, AS_OF)] == [rows[0]]
    assert all(d.Filters().match(r, AS_OF) for r in rows)


# ---------- curva semanal ----------


def test_weekly_series_cumulative_by_original_due_date():
    rows = [
        row(due=date(2026, 10, 30), original=date(2026, 10, 7)),  # reprogramada: la línea base no se mueve
        row(Status.COMPLETADA, due=date(2026, 10, 14), completed=date(2026, 10, 9)),
        row(Status.COMPLETADA, due=date(2026, 10, 20)),  # importada sin fecha de cierre: desde la primera semana
        row(Status.CANCELADA, due=date(2026, 10, 5)),  # fuera
        row(due=date(2026, 10, 21)),
    ]
    weeks = d.weekly_series(rows, start=date(2026, 9, 30), end=date(2026, 10, 21), today=AS_OF)
    assert [w.start for w in weeks] == [date(2026, 9, 28), date(2026, 10, 5), date(2026, 10, 12), date(2026, 10, 19)]
    assert [w.planeadas for w in weeks] == [0, 1, 2, 4]
    assert [w.cumplidas for w in weeks] == [1, 2, None, None]  # semanas futuras sin dato


def test_weekly_series_limited_to_last_weeks():
    weeks = d.weekly_series([row()], start=date(2020, 1, 1), end=date(2027, 1, 1), today=AS_OF)
    assert len(weeks) == d.MAX_WEEKS and weeks[-1].start == date(2026, 12, 28)


def test_weekly_series_end_before_start_is_one_week():
    weeks = d.weekly_series([row()], start=date(2026, 10, 7), end=date(2026, 10, 1), today=AS_OF)
    assert [w.start for w in weeks] == [date(2026, 10, 5)]


# ---------- resumen ----------


def test_summarize_counts_and_compliance_with_each_threshold():
    rows = [
        row(due=date(2026, 10, 20), warn=15),  # por vencer con 15
        row(due=date(2026, 10, 20), warn=5),  # al día con 5
        row(Status.COMPLETADA, due=date(2026, 10, 1), completed=date(2026, 9, 30)),
        row(Status.CANCELADA),
    ]
    s = d.summarize(rows, today=AS_OF, series_start=date(2026, 9, 1), series_end=date(2026, 12, 31))
    assert s.by_status == {"pendiente": 2, "completada": 1, "cancelada": 1}
    assert s.by_condition == {"por_vencer": 1, "al_dia": 1, "cumplida": 1, "cancelada": 1}
    assert (s.compliance.total, s.compliance.por_vencer, s.compliance.cumplimiento_a_la_fecha) == (3, 1, 1.0)
    assert set(s.groups) == {"priority", "category", "district", "farm"}


def test_weekly_series_window_always_keeps_this_week():
    """Meta a más de 104 semanas: la ventana no deja fuera la semana de hoy (si no, no habría cumplidas)."""
    weeks = d.weekly_series([row()], start=date(2026, 1, 5), end=date(2029, 12, 31), today=AS_OF)
    assert len(weeks) == d.MAX_WEEKS
    assert weeks[0].start <= d.monday(AS_OF) <= weeks[-1].start
    assert any(w.cumplidas is not None for w in weeks)


def test_weekly_series_sunday_and_late_completion():
    rows = [
        row(Status.COMPLETADA, due=date(2026, 10, 1), completed=date(2026, 10, 4)),  # tarde, domingo
        row(Status.COMPLETADA, due=date(2026, 10, 1), completed=date(2026, 10, 5)),  # lunes siguiente
    ]
    weeks = d.weekly_series(rows, start=date(2026, 9, 28), end=date(2026, 10, 11), today=AS_OF)
    # cuentan en la semana de su cierre real, no en la de la fecha límite original
    assert [(w.planeadas, w.cumplidas) for w in weeks] == [(2, 1), (2, 2)]


# ---------- "Día X de Y" del plan (tiempo transcurrido) ----------


@pytest.mark.parametrize(
    ("start", "target", "day", "total", "elapsed"),
    [
        (date(2026, 10, 2), date(2026, 10, 11), 10, 10, 1.0),  # hoy es el último día
        (AS_OF, date(2026, 10, 20), 1, 10, 0.1),  # primer día del plan
        (date(2026, 10, 7), date(2026, 10, 16), 5, 10, 0.5),
        (date(2026, 10, 12), date(2026, 10, 21), 0, 10, 0.0),  # aún no empieza
        (date(2026, 9, 1), date(2026, 9, 10), 10, 10, 1.0),  # ya terminó: no pasa de Y
    ],
)
def test_countdown_day_of_plan(start, target, day, total, elapsed):
    c = d.countdown(target, AS_OF, 15, start=start)
    assert (c.start, c.day, c.total_days, c.elapsed) == (start, day, total, elapsed)


def test_countdown_without_start_or_start_after_target_has_no_day():
    assert d.countdown(date(2026, 10, 20), AS_OF, 15).day is None
    c = d.countdown(date(2026, 10, 20), AS_OF, 15, start=date(2026, 10, 25))
    assert (c.day, c.total_days, c.elapsed) == (None, None, None)

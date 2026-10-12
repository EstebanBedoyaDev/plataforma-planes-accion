from datetime import date

import pytest

from app.domain.condition import (
    ActionDates,
    Condition,
    Status,
    compute_compliance,
    compute_condition,
    expected_progress,
    real_progress,
)

TODAY = date(2026, 10, 11)
DUE = date(2026, 10, 30)


def a(status=Status.PENDIENTE, due=DUE, **kw):
    return ActionDates(status=status, start_date=date(2026, 9, 17), due_date=due, **kw)


@pytest.mark.parametrize(
    "action,expected",
    [
        (a(), Condition.AL_DIA),
        (a(due=date(2026, 10, 18)), Condition.POR_VENCER),  # 7 días exactos
        (a(due=date(2026, 10, 19)), Condition.AL_DIA),  # 8 días
        (a(due=TODAY), Condition.POR_VENCER),  # vence hoy: aún no está vencida
        (a(due=date(2026, 10, 10)), Condition.VENCIDA),
        (a(Status.EN_PROGRESO, due=date(2026, 9, 30)), Condition.VENCIDA),  # caso real RH #17
        (a(Status.COMPLETADA, completed_at=date(2026, 10, 1)), Condition.CUMPLIDA),
        (a(Status.COMPLETADA, due=date(2026, 9, 30), completed_at=date(2026, 10, 1)), Condition.CUMPLIDA_TARDE),
        (a(Status.COMPLETADA, completed_at=None), Condition.CUMPLIDA),  # importada sin fecha
        (a(Status.CANCELADA, due=date(2026, 1, 1)), Condition.CANCELADA),
        (a(Status.EN_REVISION, due=date(2026, 10, 1), submitted_at=date(2026, 9, 30)), Condition.EN_REVISION),
        (a(Status.EN_REVISION, due=date(2026, 10, 1), submitted_at=date(2026, 10, 5)), Condition.VENCIDA),
    ],
)
def test_condition(action, expected):
    assert compute_condition(action, TODAY) == expected


def test_warn_days_configurable():
    assert compute_condition(a(due=date(2026, 10, 25)), TODAY, warn_days=15) == Condition.POR_VENCER


def test_expected_progress_matches_excel_formula():
    # Excel K: 1-((G-HOY)/(G-F)) acotado a [0,1]
    act = a()
    excel = 1 - ((DUE - TODAY).days / (DUE - date(2026, 9, 17)).days)
    assert expected_progress(act, TODAY) == pytest.approx(excel)
    assert expected_progress(act, date(2026, 1, 1)) == 0
    assert expected_progress(act, date(2027, 1, 1)) == 1


def test_real_progress_caps_at_99_without_approval():
    assert real_progress(a(Status.EN_PROGRESO, progress_pct=100)) == 0.99
    assert real_progress(a(Status.COMPLETADA)) == 1.0


def test_compliance_indicators():
    actions = [
        a(Status.COMPLETADA, due=date(2026, 10, 1), completed_at=date(2026, 9, 30)),  # a tiempo, exigible
        a(Status.COMPLETADA, due=date(2026, 10, 1), completed_at=date(2026, 10, 3)),  # tarde, exigible
        a(due=date(2026, 10, 5)),  # vencida
        a(due=date(2026, 12, 1)),  # al día
        a(Status.CANCELADA, due=date(2026, 9, 1)),  # no cuenta
    ]
    c = compute_compliance(actions, TODAY)
    assert c.total == 4
    assert c.avance_plan == 0.5
    assert c.exigibles == 3
    assert c.cumplimiento_a_la_fecha == pytest.approx(2 / 3)
    assert c.oportunidad == 0.5
    assert c.vencidas == 1


def test_compliance_empty_is_none_not_zero_division():
    c = compute_compliance([], TODAY)
    assert c.avance_plan is None and c.cumplimiento_a_la_fecha is None


def test_imported_completed_without_date_not_counted_as_on_time():
    c = compute_compliance([a(Status.COMPLETADA, completed_at=None)], TODAY)
    assert c.completadas == 1 and c.completadas_a_tiempo == 0

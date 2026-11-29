from datetime import date

import pytest

from app.domain.condition import (
    DEFAULT_WARN_DAYS,
    ActionDates,
    Compliance,
    Condition,
    Status,
    compute_compliance,
    compute_condition,
    expected_progress,
    real_progress,
    sum_compliance,
)

TODAY = date(2026, 10, 11)
DUE = date(2026, 10, 30)


def a(status=Status.PENDIENTE, due=DUE, **kw):
    return ActionDates(status=status, start_date=date(2026, 9, 17), due_date=due, **kw)


@pytest.mark.parametrize(
    "action,expected",
    [
        (a(), Condition.AL_DIA),
        (a(due=date(2026, 10, 26)), Condition.POR_VENCER),  # 15 días exactos (umbral por defecto)
        (a(due=date(2026, 10, 27)), Condition.AL_DIA),  # 16 días
        (a(due=TODAY), Condition.POR_VENCER),  # vence hoy: aún no está vencida
        (a(due=date(2026, 10, 10)), Condition.VENCIDA),
        (a(Status.EN_PROGRESO, due=date(2026, 9, 30)), Condition.VENCIDA),  # caso real RH #17
        (a(Status.COMPLETADA, completed_at=date(2026, 10, 1)), Condition.CUMPLIDA),
        (a(Status.COMPLETADA, due=date(2026, 9, 30), completed_at=date(2026, 10, 1)), Condition.CUMPLIDA_TARDE),
        (a(Status.COMPLETADA, completed_at=None), Condition.CUMPLIDA),  # importada sin fecha
        (a(Status.CANCELADA, due=date(2026, 1, 1)), Condition.CANCELADA),
        (a(Status.EN_REVISION, due=date(2026, 10, 1), submitted_at=date(2026, 9, 30)), Condition.EN_REVISION),
        (a(Status.EN_REVISION, due=date(2026, 10, 1), submitted_at=date(2026, 10, 5)), Condition.VENCIDA),
        # bordes: enviada o completada justo el día límite cuenta como a tiempo
        (a(Status.EN_REVISION, due=date(2026, 10, 1), submitted_at=date(2026, 10, 1)), Condition.EN_REVISION),
        (a(Status.COMPLETADA, due=date(2026, 10, 1), completed_at=date(2026, 10, 1)), Condition.CUMPLIDA),
    ],
)
def test_condition(action, expected):
    assert compute_condition(action, TODAY) == expected


def test_warn_days_configurable():
    assert compute_condition(a(due=date(2026, 10, 18)), TODAY, warn_days=7) == Condition.POR_VENCER
    assert compute_condition(a(due=date(2026, 10, 19)), TODAY, warn_days=7) == Condition.AL_DIA


def test_default_warn_days_is_15():
    assert DEFAULT_WARN_DAYS == 15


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
    # Cumplimiento a la fecha = completadas / total sin canceladas (decisión del cliente, 2026-11-29)
    assert c.cumplimiento_a_la_fecha == 0.5
    assert c.oportunidad == 0.5
    assert c.vencidas == 1


def test_due_today_is_por_vencer_and_counts_in_total():
    """Vence hoy: aún no está vencida (§3) y, abierta, resta en cumplimiento a la fecha como cualquier otra."""
    c = compute_compliance([a(due=TODAY)], TODAY)
    assert (c.total, c.completadas, c.por_vencer, c.vencidas) == (1, 0, 1, 0)
    assert c.cumplimiento_a_la_fecha == 0


def test_compliance_counts_future_due_dates():
    """Caso real de Infraestructura (2026-11-29): 166 acciones sin ninguna vencida y 12 completadas. Antes salía
    "Sin exigibles"; ahora 12 / 166 ≈ 7 %."""
    done = [a(Status.COMPLETADA, due=date(2026, 12, 15), completed_at=date(2026, 10, 1)) for _ in range(12)]
    open_ = [a(due=date(2026, 12, 15)) for _ in range(154)]
    c = compute_compliance(done + open_, TODAY)
    assert (c.total, c.completadas, c.vencidas) == (166, 12, 0)
    assert c.cumplimiento_a_la_fecha == pytest.approx(12 / 166)
    assert round(c.cumplimiento_a_la_fecha * 100) == 7


def test_late_completion_counts_in_compliance_not_in_timeliness():
    c = compute_compliance(
        [a(Status.COMPLETADA, due=date(2026, 10, 1), completed_at=date(2026, 10, 3)), a(due=date(2026, 12, 1))], TODAY
    )
    assert c.cumplimiento_a_la_fecha == 0.5 and c.oportunidad == 0


def test_only_cancelled_is_none():
    c = compute_compliance([a(Status.CANCELADA)], TODAY)
    assert c.total == 0 and c.cumplimiento_a_la_fecha is None


def test_completed_on_due_date_counts_as_on_time():
    c = compute_compliance([a(Status.COMPLETADA, due=date(2026, 10, 1), completed_at=date(2026, 10, 1))], TODAY)
    assert c.oportunidad == 1


def test_compliance_empty_is_none_not_zero_division():
    c = compute_compliance([], TODAY)
    assert c.cumplimiento_a_la_fecha is None


def test_imported_completed_without_date_not_counted_as_on_time():
    c = compute_compliance([a(Status.COMPLETADA, completed_at=None)], TODAY)
    assert c.completadas == 1 and c.completadas_a_tiempo == 0


def test_sum_compliance_adds_counters_and_recomputes_ratios():
    rh = compute_compliance([a(Status.COMPLETADA, due=date(2026, 10, 1), completed_at=date(2026, 9, 30))], TODAY)
    sso = compute_compliance([a(due=date(2026, 10, 5)), a(due=date(2026, 10, 20))], TODAY, warn_days=15)
    total = sum_compliance([rh, sso])
    assert total.total == 3 and total.completadas == 1
    assert total.vencidas == 1 and total.por_vencer == 1
    assert total.cumplimiento_a_la_fecha == pytest.approx(1 / 3)


def test_sum_compliance_empty():
    assert sum_compliance([]) == Compliance(0, 0, 0, 0, 0, 0)

"""Elegibilidad de los avisos de plazos (reglas-negocio §5). Puro: `today` siempre inyectado.

AS_OF (2026-10-11) es domingo; el lunes siguiente es 2026-10-12 (semana ISO 2026-W42).
"""

from datetime import date, timedelta

import pytest

from app.domain.alerts import (
    EXTRA_WARNING_DAYS,
    DeadlineNotice,
    NoticeKind,
    can_receive,
    deadline_dedupe_key,
    deadline_notice,
    event_dedupe_key,
    iso_week,
    summaries_due,
    summary_dedupe_key,
)
from app.domain.condition import Status
from app.domain.plans import PlanStatus

AS_OF = date(2026, 10, 11)
MONDAY = date(2026, 10, 12)
K = NoticeKind


def notice(today=AS_OF, *, due, warn_days=15, status=Status.PENDIENTE, plan_status=PlanStatus.ACTIVO, **kw):
    kw.setdefault("has_responsible", True)
    return deadline_notice(today=today, due_date=due, warn_days=warn_days, status=status, plan_status=plan_status, **kw)


def kind(n: DeadlineNotice | None) -> NoticeKind | None:
    return n.kind if n else None


def test_dates_are_what_the_tests_assume():
    assert AS_OF.isoweekday() == 7 and MONDAY.isoweekday() == 1
    assert iso_week(MONDAY) == "2026-W42" and iso_week(AS_OF) == "2026-W41"


# ---------- ventana de plazos ----------


@pytest.mark.parametrize(
    "days,expected",
    [
        (16, None),  # fuera de la ventana de 15 días
        (15, K.POR_VENCER),  # entra en la ventana (días de aviso del departamento)
        (4, K.POR_VENCER),
        (3, K.FALTAN_3),  # aviso adicional a 3 días
        (2, K.FALTAN_3),  # el día −3 no corrió: sigue aplicando el más urgente
        (1, K.FALTAN_3),
        (0, K.VENCE_HOY),
        (-1, K.VENCIDA),
        (-30, K.VENCIDA),  # primera vez que se avisa, aunque lleve días vencida
    ],
)
def test_most_urgent_notice_for_each_day(days, expected):
    assert kind(notice(due=AS_OF + timedelta(days=days))) == expected


def test_days_remaining_travel_with_the_notice():
    n = notice(due=AS_OF + timedelta(days=2))
    assert n == DeadlineNotice(K.FALTAN_3, "", 2)
    assert notice(due=AS_OF - timedelta(days=5)).days_remaining == -5


def test_warn_days_of_the_department_set_the_window():
    due = AS_OF + timedelta(days=20)
    assert notice(due=due, warn_days=15) is None
    assert kind(notice(due=due, warn_days=30)) == K.POR_VENCER


def test_small_warn_days_let_the_3_day_notice_win():
    """Con días de aviso ≤ 3 sale el de 3 días (más urgente) y "por vencer" no; con 0, el primero es "vence hoy"."""
    assert kind(notice(due=AS_OF + timedelta(days=3), warn_days=1)) == K.FALTAN_3
    assert kind(notice(due=AS_OF + timedelta(days=2), warn_days=2)) == K.FALTAN_3
    assert notice(due=AS_OF + timedelta(days=5), warn_days=0) is None
    assert kind(notice(due=AS_OF, warn_days=0)) == K.VENCE_HOY


def test_extra_warning_is_three_days():
    assert EXTRA_WARNING_DAYS == 3


# ---------- vencida y recordatorio semanal ----------


def test_overdue_once_then_nothing_the_same_week():
    due = date(2026, 10, 7)  # miércoles W41
    assert kind(notice(date(2026, 10, 8), due=due)) == K.VENCIDA
    # Ya avisada el jueves: viernes, sábado y domingo de la misma semana, nada.
    for d in (date(2026, 10, 9), date(2026, 10, 10), AS_OF):
        assert notice(d, due=due, overdue_notified_on=date(2026, 10, 8)) is None


def test_weekly_reminder_on_monday_while_overdue():
    due = date(2026, 10, 7)
    n = notice(MONDAY, due=due, overdue_notified_on=date(2026, 10, 8))
    assert n == DeadlineNotice(K.VENCIDA_RECORDATORIO, "2026-W42", -5)
    # Una semana después, otro recordatorio con su propia semana (clave distinta).
    n2 = notice(MONDAY + timedelta(days=7), due=due, overdue_notified_on=date(2026, 10, 8))
    assert n2.period == "2026-W43"


def test_no_reminder_in_the_same_iso_week_as_the_first_overdue_notice():
    """Si vence el domingo y el primer aviso sale el lunes, el recordatorio de esa semana no sale."""
    assert kind(notice(MONDAY, due=AS_OF)) == K.VENCIDA
    assert notice(MONDAY, due=AS_OF, overdue_notified_on=MONDAY) is None
    assert notice(date(2026, 10, 14), due=AS_OF, overdue_notified_on=MONDAY) is None


def test_reminder_when_monday_job_did_not_run():
    """Si el lunes no corrió, el recordatorio de la semana sale en la primera generación de esa semana."""
    tuesday = MONDAY + timedelta(days=1)
    n = notice(tuesday, due=date(2026, 10, 1), overdue_notified_on=date(2026, 10, 2))
    assert n.kind == K.VENCIDA_RECORDATORIO and n.period == "2026-W42"


# ---------- exclusiones ----------


@pytest.mark.parametrize("status", [Status.EN_REVISION, Status.COMPLETADA, Status.CANCELADA])
def test_only_open_not_in_review_actions(status):
    assert notice(due=AS_OF, status=status) is None
    assert notice(due=AS_OF - timedelta(days=3), status=status) is None


def test_in_progress_counts_like_pending():
    assert kind(notice(due=AS_OF, status=Status.EN_PROGRESO)) == K.VENCE_HOY


@pytest.mark.parametrize("plan_status", [PlanStatus.BORRADOR, PlanStatus.CERRADO])
def test_only_active_plans(plan_status):
    assert notice(due=AS_OF, plan_status=plan_status) is None


def test_without_responsible_nothing():
    assert notice(due=AS_OF, has_responsible=False) is None


# ---------- claves de deduplicación ----------


def test_rescheduled_action_gets_new_keys():
    """La clave incluye la fecha límite: al reprogramar, los avisos vuelven a aplicar con la fecha nueva."""
    old = deadline_dedupe_key(7, K.POR_VENCER, 42, date(2026, 10, 20), "")
    new = deadline_dedupe_key(7, K.POR_VENCER, 42, date(2026, 11, 20), "")
    assert old != new
    assert old == "por_vencer:u7:a42:2026-10-20"


def test_changed_warn_days_do_not_duplicate():
    """Subir los días de aviso no cambia la clave: un "por vencer" ya creado no se repite."""
    due = AS_OF + timedelta(days=10)
    k1 = deadline_dedupe_key(7, notice(due=due, warn_days=15).kind, 42, due, "")
    k2 = deadline_dedupe_key(7, notice(due=due, warn_days=30).kind, 42, due, "")
    assert k1 == k2


def test_keys_differ_by_recipient_kind_and_week():
    due = date(2026, 10, 1)
    keys = {
        deadline_dedupe_key(7, K.VENCIDA, 42, due, ""),
        deadline_dedupe_key(8, K.VENCIDA, 42, due, ""),
        deadline_dedupe_key(7, K.VENCIDA_RECORDATORIO, 42, due, "2026-W42"),
        deadline_dedupe_key(7, K.VENCIDA_RECORDATORIO, 42, due, "2026-W43"),
        event_dedupe_key(7, K.ASIGNADA, 42, audit_id=100),
        event_dedupe_key(7, K.ASIGNADA, 42, audit_id=101),
        summary_dedupe_key(7, K.RESUMEN_DEPARTAMENTO, "2026-W42", department_id=3),
        summary_dedupe_key(7, K.RESUMEN_DEPARTAMENTO, "2026-W42", department_id=4),
        summary_dedupe_key(7, K.RESUMEN_PLANTA, "2026-W42"),
    }
    assert len(keys) == 9
    assert all(len(k) <= 190 for k in keys)


# ---------- el job no corrió un día ----------


def test_skipped_day_sends_only_the_most_urgent():
    """Por vencer creado el día −10; el job no corre los días −3 a −1; el día 0 solo sale "vence hoy"."""
    due = AS_OF + timedelta(days=10)
    sent = {notice(AS_OF, due=due).kind}
    sent.add(notice(due, due=due).kind)
    assert sent == {K.POR_VENCER, K.VENCE_HOY}  # "faltan 3" nunca se envía después


def test_action_created_inside_the_window():
    """Nace a 2 días de vencer: solo el aviso de 3 días, no también "por vencer"."""
    assert kind(notice(due=AS_OF + timedelta(days=2))) == K.FALTAN_3


# ---------- resúmenes semanales y destinatarios ----------


def test_summaries_on_first_generation_of_the_iso_week():
    assert summaries_due(MONDAY, previous_generation=None)
    assert summaries_due(MONDAY, previous_generation=AS_OF)  # domingo = semana anterior
    assert not summaries_due(MONDAY + timedelta(days=1), previous_generation=MONDAY)
    # Lunes caído: el martes es la primera generación de la semana.
    assert summaries_due(MONDAY + timedelta(days=1), previous_generation=AS_OF)


@pytest.mark.parametrize(
    "active,email,accepted,expected",
    [
        (True, "a@example.com", True, True),
        (False, "a@example.com", True, False),  # inactivo
        (True, None, True, False),  # sin correo
        (True, "", True, False),
        (True, "a@example.com", False, False),  # invitación sin aceptar
    ],
)
def test_can_receive(active, email, accepted, expected):
    assert can_receive(active=active, email=email, accepted=accepted) is expected

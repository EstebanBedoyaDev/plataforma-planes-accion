"""Cumplimiento marcado por el aprobador, sin evidencias (decisión del cliente, 2026-11-28; reglas-negocio §2.2).

Con `EVIDENCIAS_HABILITADAS=false` (por defecto) solo un coordinador de planta ("Aprobador") marca una acción como
cumplida, desde pendiente, en progreso o en revisión, y nunca la propia. Con la bandera encendida vuelve el flujo
anterior (test_workflow.py y test_available_targets.py).
"""

from datetime import date, timedelta

import pytest

from app.domain.completion import NOTE_MAX, CompletionError, check_completion, clean_note
from app.domain.condition import Status as S
from app.domain.workflow import (
    TransitionError,
    TransitionForbidden,
    available_targets,
    check_transition,
    is_mark_done,
    requires_comment,
)

AS_OF = date(2026, 10, 11)
PLAN_START = date(2026, 9, 1)
OPEN = (S.PENDIENTE, S.EN_PROGRESO, S.EN_REVISION)


def ok(cur, tgt, **kw):
    params = {
        "is_plant_coordinator": False,
        "has_pending_evidence": False,
        "comment": None,
        "actor_is_responsible": False,
        "actor_uploaded_any_evidence": False,
        "evidences_enabled": False,
    } | kw
    check_transition(cur, tgt, **params)


def targets(current, *, coord=False, has_resp=True, own=False, pending=False, uploaded=False):
    return available_targets(
        current,
        is_plant_coordinator=coord,
        has_responsible=has_resp,
        actor_is_responsible=own,
        has_pending_evidence=pending,
        actor_uploaded_any_evidence=uploaded,
        evidences_enabled=False,
    )


# ---------- quién marca cumplida ----------


@pytest.mark.parametrize("cur", OPEN)
def test_coordinator_marks_done_from_any_open_status(cur):
    ok(cur, S.COMPLETADA, is_plant_coordinator=True, has_pending_evidence=cur == S.EN_REVISION)


@pytest.mark.parametrize("cur", OPEN)
def test_only_a_coordinator_marks_done(cur):
    # jefe, responsable, gerencia y admin llegan aquí como "no coordinador de planta"
    with pytest.raises(TransitionForbidden, match="Solo un aprobador"):
        ok(cur, S.COMPLETADA)
    with pytest.raises(TransitionForbidden, match="Solo un aprobador"):
        ok(cur, S.COMPLETADA, actor_is_responsible=True)


@pytest.mark.parametrize("cur", OPEN)
def test_nobody_marks_own_action_done(cur):
    with pytest.raises(TransitionForbidden, match="propia"):
        ok(cur, S.COMPLETADA, is_plant_coordinator=True, actor_is_responsible=True)


def test_uploader_of_old_evidence_cannot_close_an_action_in_review():
    with pytest.raises(TransitionForbidden, match="subió evidencia"):
        ok(
            S.EN_REVISION,
            S.COMPLETADA,
            is_plant_coordinator=True,
            has_pending_evidence=True,
            actor_uploaded_any_evidence=True,
        )


def test_mark_done_needs_no_comment():
    for cur in OPEN:
        assert not requires_comment(cur, S.COMPLETADA)


@pytest.mark.parametrize("cur", (S.PENDIENTE, S.EN_PROGRESO))
def test_cannot_send_to_review_with_evidences_off(cur):
    with pytest.raises(TransitionError, match="evidencias están desactivadas"):
        ok(cur, S.EN_REVISION, actor_is_responsible=True, has_pending_evidence=True)


def test_return_from_review_still_needs_comment():
    with pytest.raises(TransitionError, match="comentario"):
        ok(S.EN_REVISION, S.EN_PROGRESO, is_plant_coordinator=True)
    ok(S.EN_REVISION, S.EN_PROGRESO, is_plant_coordinator=True, comment="Falta la confirmación")


def test_reopen_only_coordinator_with_comment():
    with pytest.raises(TransitionForbidden):
        ok(S.COMPLETADA, S.EN_PROGRESO, comment="motivo")
    with pytest.raises(TransitionForbidden, match="propia"):
        ok(S.COMPLETADA, S.EN_PROGRESO, is_plant_coordinator=True, actor_is_responsible=True, comment="motivo")
    with pytest.raises(TransitionError, match="comentario"):
        ok(S.COMPLETADA, S.EN_PROGRESO, is_plant_coordinator=True, comment="  ")
    ok(S.COMPLETADA, S.EN_PROGRESO, is_plant_coordinator=True, comment="Se volvió a abrir el hallazgo")


@pytest.mark.parametrize(
    ("cur", "tgt", "expected"),
    [
        (S.PENDIENTE, S.COMPLETADA, True),
        (S.EN_PROGRESO, S.COMPLETADA, True),
        (S.EN_REVISION, S.COMPLETADA, True),
        (S.EN_REVISION, S.EN_PROGRESO, False),
        (S.COMPLETADA, S.EN_PROGRESO, False),
    ],
)
def test_is_mark_done(cur, tgt, expected):
    assert is_mark_done(cur, tgt, evidences_enabled=False) is expected
    assert is_mark_done(cur, tgt, evidences_enabled=True) is False


# ---------- lo que la UI ofrece ----------


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        (S.PENDIENTE, [S.COMPLETADA, S.CANCELADA]),
        (S.EN_PROGRESO, [S.COMPLETADA, S.CANCELADA]),
        (S.EN_REVISION, [S.EN_PROGRESO, S.COMPLETADA, S.CANCELADA]),
        (S.COMPLETADA, [S.EN_PROGRESO]),
        (S.CANCELADA, [S.PENDIENTE]),
    ],
)
def test_coordinator_of_someone_elses_action(current, expected):
    assert targets(current, coord=True, pending=current == S.EN_REVISION) == expected


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        (S.PENDIENTE, [S.EN_PROGRESO]),
        (S.EN_PROGRESO, [S.PENDIENTE]),  # nunca en revisión: sin evidencias
        (S.EN_REVISION, []),
        (S.COMPLETADA, []),
        (S.CANCELADA, []),
    ],
)
def test_responsible(current, expected):
    assert targets(current, own=True, pending=True, uploaded=True) == expected


@pytest.mark.parametrize("current", list(S))
def test_coordinator_responsible_never_gets_mark_done(current):
    assert S.COMPLETADA not in targets(current, coord=True, own=True)


@pytest.mark.parametrize("current", list(S))
def test_others_get_nothing(current):
    assert targets(current) == []


# ---------- fecha de cumplimiento y nota ----------


@pytest.mark.parametrize("d", [AS_OF, AS_OF - timedelta(days=1), PLAN_START])
def test_completion_date_ok(d):
    check_completion(d, today=AS_OF, plan_start=PLAN_START)


def test_completion_date_cannot_be_future():
    with pytest.raises(CompletionError, match="futura"):
        check_completion(AS_OF + timedelta(days=1), today=AS_OF, plan_start=PLAN_START)


def test_completion_date_cannot_be_before_plan_start():
    with pytest.raises(CompletionError, match="inicio del plan"):
        check_completion(PLAN_START - timedelta(days=1), today=AS_OF, plan_start=PLAN_START)


def test_note_is_optional_trimmed_and_limited():
    assert clean_note(None) is None
    assert clean_note("   ") is None
    assert clean_note("  Confirmado por correo  ") == "Confirmado por correo"
    assert clean_note("x" * NOTE_MAX) == "x" * NOTE_MAX
    with pytest.raises(CompletionError, match="500"):
        clean_note("x" * (NOTE_MAX + 1))

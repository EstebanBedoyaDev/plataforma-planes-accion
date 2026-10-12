import pytest

from app.domain.condition import Status as S
from app.domain.workflow import TransitionError, check_transition


def ok(cur, tgt, **kw):
    params = {
        "is_coordinator": False,
        "has_pending_evidence": False,
        "comment": None,
        "actor_is_responsible": False,
    } | kw
    check_transition(cur, tgt, **params)


def test_responsible_happy_path():
    ok(S.PENDIENTE, S.EN_PROGRESO)
    ok(S.EN_PROGRESO, S.EN_REVISION, has_pending_evidence=True)


def test_cannot_submit_without_evidence():
    with pytest.raises(TransitionError, match="evidencia"):
        ok(S.EN_PROGRESO, S.EN_REVISION)


def test_only_coordinator_approves():
    with pytest.raises(TransitionError, match="coordinador"):
        ok(S.EN_REVISION, S.COMPLETADA)
    ok(S.EN_REVISION, S.COMPLETADA, is_coordinator=True)


def test_coordinator_cannot_approve_own_action():
    with pytest.raises(TransitionError, match="propia"):
        ok(S.EN_REVISION, S.COMPLETADA, is_coordinator=True, actor_is_responsible=True)


def test_rejection_requires_comment():
    with pytest.raises(TransitionError, match="comentario"):
        ok(S.EN_REVISION, S.EN_PROGRESO, is_coordinator=True)
    ok(S.EN_REVISION, S.EN_PROGRESO, is_coordinator=True, comment="Falta la lista de asistencia")


def test_cannot_jump_to_completed():
    with pytest.raises(TransitionError, match="no permitida"):
        ok(S.PENDIENTE, S.COMPLETADA, is_coordinator=True)


def test_actor_flag_is_mandatory():
    with pytest.raises(TypeError):
        check_transition(S.EN_REVISION, S.COMPLETADA, is_coordinator=True, has_pending_evidence=True, comment=None)


def test_reactivation_requires_comment():
    with pytest.raises(TransitionError, match="comentario"):
        ok(S.CANCELADA, S.PENDIENTE, is_coordinator=True)

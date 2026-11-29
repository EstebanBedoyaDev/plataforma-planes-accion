import pytest

from app.domain.condition import Status as S
from app.domain.workflow import PLANT_COORDINATOR_ONLY, TransitionError, check_transition


def ok(cur, tgt, **kw):
    params = {
        "is_plant_coordinator": False,
        "has_pending_evidence": False,
        "comment": None,
        "actor_is_responsible": False,
        "actor_uploaded_any_evidence": False,
        "evidences_enabled": True,  # flujo anterior; el de cumplimiento directo: test_completion_domain.py
    } | kw
    check_transition(cur, tgt, **params)


APPROVE = (S.EN_REVISION, S.COMPLETADA)
REJECT = (S.EN_REVISION, S.EN_PROGRESO)
REOPEN = (S.COMPLETADA, S.EN_PROGRESO)
REACTIVATE = (S.CANCELADA, S.PENDIENTE)
CANCELS = [(s, S.CANCELADA) for s in (S.PENDIENTE, S.EN_PROGRESO, S.EN_REVISION)]
RESERVED = [APPROVE, REJECT, REOPEN, REACTIVATE, *CANCELS]


# Marcar cumplida sin evidencias (decisión del cliente, 2026-11-28): también reservadas al aprobador.
MARK_DONE = [(S.PENDIENTE, S.COMPLETADA), (S.EN_PROGRESO, S.COMPLETADA)]


def test_reserved_set_is_exactly_the_nine_coordinator_transitions():
    assert set(RESERVED) | set(MARK_DONE) == PLANT_COORDINATOR_ONLY


def test_responsible_happy_path():
    ok(S.PENDIENTE, S.EN_PROGRESO)
    ok(S.EN_PROGRESO, S.EN_REVISION, has_pending_evidence=True)


def test_responsible_can_return_to_pending():
    ok(S.EN_PROGRESO, S.PENDIENTE, actor_is_responsible=True)


def test_cannot_submit_without_evidence():
    with pytest.raises(TransitionError, match="evidencia"):
        ok(S.EN_PROGRESO, S.EN_REVISION)


@pytest.mark.parametrize(("cur", "tgt"), RESERVED)
def test_only_plant_coordinator_does_reserved_transitions(cur, tgt):
    with pytest.raises(TransitionError, match="Solo un aprobador"):
        ok(cur, tgt, comment="motivo")
    ok(cur, tgt, is_plant_coordinator=True, comment="motivo")


@pytest.mark.parametrize(("cur", "tgt"), RESERVED)
def test_role_error_does_not_mention_admin(cur, tgt):
    with pytest.raises(TransitionError) as exc:
        ok(cur, tgt, comment="motivo")
    assert "admin" not in str(exc.value).lower()


@pytest.mark.parametrize(("cur", "tgt"), RESERVED)
def test_nobody_manages_own_action(cur, tgt):
    with pytest.raises(TransitionError, match="propia"):
        ok(cur, tgt, is_plant_coordinator=True, actor_is_responsible=True, comment="motivo")


@pytest.mark.parametrize(("cur", "tgt"), [APPROVE, REJECT])
def test_evidence_uploader_cannot_approve_or_reject(cur, tgt):
    with pytest.raises(TransitionError, match="subió evidencia"):
        ok(cur, tgt, is_plant_coordinator=True, actor_uploaded_any_evidence=True, comment="motivo")


@pytest.mark.parametrize(("cur", "tgt"), [REOPEN, REACTIVATE, *CANCELS])
def test_evidence_uploader_can_still_cancel_reopen_reactivate(cur, tgt):
    ok(cur, tgt, is_plant_coordinator=True, actor_uploaded_any_evidence=True, comment="motivo")


@pytest.mark.parametrize(("cur", "tgt"), CANCELS)
def test_evidence_uploader_cannot_cancel_with_pending_evidence(cur, tgt):
    # Cancelar rechaza las evidencias pendientes: quien subió evidencia no lo hace.
    with pytest.raises(TransitionError, match="subió evidencia"):
        ok(
            cur,
            tgt,
            is_plant_coordinator=True,
            actor_uploaded_any_evidence=True,
            has_pending_evidence=True,
            comment="m",
        )


def test_rejection_requires_comment():
    for blank in (None, "", "   "):
        with pytest.raises(TransitionError, match="comentario"):
            ok(*REJECT, is_plant_coordinator=True, comment=blank)
    ok(*REJECT, is_plant_coordinator=True, comment="Falta la lista de asistencia")


@pytest.mark.parametrize(("cur", "tgt"), [REOPEN, REACTIVATE, *CANCELS])
def test_reopen_cancel_reactivate_require_comment(cur, tgt):
    with pytest.raises(TransitionError, match="comentario"):
        ok(cur, tgt, is_plant_coordinator=True, comment="   ")


def test_approval_does_not_require_comment():
    ok(*APPROVE, is_plant_coordinator=True)


@pytest.mark.parametrize(("cur", "tgt"), MARK_DONE)
def test_with_evidences_on_cannot_jump_to_completed(cur, tgt):
    with pytest.raises(TransitionError, match="aprobar su evidencia"):
        ok(cur, tgt, is_plant_coordinator=True)


@pytest.mark.parametrize("missing", ["actor_is_responsible", "actor_uploaded_any_evidence"])
def test_actor_flags_are_mandatory(missing):
    params = {
        "is_plant_coordinator": True,
        "has_pending_evidence": True,
        "comment": None,
        "actor_is_responsible": False,
        "actor_uploaded_any_evidence": False,
    }
    del params[missing]
    with pytest.raises(TypeError):
        check_transition(*APPROVE, **params)

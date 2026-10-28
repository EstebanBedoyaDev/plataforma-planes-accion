"""Estados del plan (docs/reglas-negocio.md §2.3): borrador → activo → cerrado, y cerrado → activo con motivo."""

import pytest

from app.domain.condition import Status
from app.domain.plans import (
    OPEN_ACTION_STATUSES,
    PlanStatus,
    PlanTransitionError,
    check_plan_transition,
    requires_reason,
)

B, A, C = PlanStatus.BORRADOR, PlanStatus.ACTIVO, PlanStatus.CERRADO


@pytest.mark.parametrize(("cur", "tgt"), [(B, A), (A, C), (C, A)])
def test_allowed_transitions(cur, tgt):
    check_plan_transition(cur, tgt)


@pytest.mark.parametrize(
    ("cur", "tgt"),
    [
        (A, B),  # nada vuelve a borrador
        (C, B),
        (B, C),  # un borrador no se cierra sin pasar por activo
        (B, B),
        (A, A),
        (C, C),
    ],
)
def test_forbidden_transitions(cur, tgt):
    with pytest.raises(PlanTransitionError):
        check_plan_transition(cur, tgt)


def test_only_reopening_requires_reason():
    assert requires_reason(C, A)
    assert not requires_reason(B, A)
    assert not requires_reason(A, C)


def test_open_action_statuses():
    assert set(OPEN_ACTION_STATUSES) == {Status.PENDIENTE, Status.EN_PROGRESO, Status.EN_REVISION}

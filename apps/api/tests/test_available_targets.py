"""Transiciones que la UI puede ofrecer (`available_targets`): las mismas que acepta `check_transition` más la
regla del servicio de que las no reservadas las hace solo el responsable actual (docs/reglas-negocio.md §2.2)."""

import pytest

from app.domain.condition import Status as S
from app.domain.workflow import ALLOWED, available_targets, check_transition, requires_comment


def _targets(current, *, coord=False, has_resp=True, own=False, pending=False, uploaded=False):
    return available_targets(
        current,
        is_plant_coordinator=coord,
        has_responsible=has_resp,
        actor_is_responsible=own,
        has_pending_evidence=pending,
        actor_uploaded_any_evidence=uploaded,
        evidences_enabled=True,  # flujo anterior; el directo: test_completion_domain.py
    )


@pytest.mark.parametrize(
    ("current", "pending", "expected"),
    [
        (S.PENDIENTE, False, [S.EN_PROGRESO]),
        (S.PENDIENTE, True, [S.EN_PROGRESO, S.EN_REVISION]),
        (S.EN_PROGRESO, False, [S.PENDIENTE]),
        (S.EN_PROGRESO, True, [S.PENDIENTE, S.EN_REVISION]),
        (S.EN_REVISION, True, []),  # aprobar y rechazar son del coordinador
        (S.COMPLETADA, False, []),
        (S.CANCELADA, False, []),
    ],
)
def test_responsible(current, pending, expected):
    assert _targets(current, own=True, pending=pending, uploaded=pending) == expected


@pytest.mark.parametrize(
    ("current", "pending", "expected"),
    [
        (S.PENDIENTE, False, [S.CANCELADA]),
        (S.EN_PROGRESO, False, [S.CANCELADA]),
        (S.EN_REVISION, True, [S.EN_PROGRESO, S.COMPLETADA, S.CANCELADA]),
        (S.COMPLETADA, False, [S.EN_PROGRESO]),
        (S.CANCELADA, False, [S.PENDIENTE]),
    ],
)
def test_coordinator_of_someone_elses_action(current, pending, expected):
    assert _targets(current, coord=True, pending=pending) == expected


@pytest.mark.parametrize("current", list(S))
def test_coordinator_responsible_gets_no_reserved_transition(current):
    got = _targets(current, coord=True, own=True, pending=True, uploaded=True)
    assert got == _targets(current, own=True, pending=True, uploaded=True)
    assert not {S.COMPLETADA, S.CANCELADA} & set(got)


def test_uploader_cannot_review_nor_cancel_with_pending_evidence():
    assert _targets(S.EN_REVISION, coord=True, pending=True, uploaded=True) == []
    # sin evidencia pendiente sí puede cancelar (no rechaza nada)
    assert _targets(S.EN_PROGRESO, coord=True, pending=False, uploaded=True) == [S.CANCELADA]


@pytest.mark.parametrize("current", list(S))
def test_other_users_get_nothing(current):
    assert _targets(current, pending=True) == []  # jefe, gerencia, otro responsable


@pytest.mark.parametrize("current", list(S))
def test_without_responsible_only_reserved(current):
    got = _targets(current, coord=True, has_resp=False, pending=True)
    assert all(t in {S.COMPLETADA, S.EN_PROGRESO, S.CANCELADA, S.PENDIENTE} for t in got)
    assert _targets(S.PENDIENTE, coord=True, has_resp=False) == [S.CANCELADA]


@pytest.mark.parametrize("current", list(S))
@pytest.mark.parametrize("coord", [False, True])
@pytest.mark.parametrize("own", [False, True])
@pytest.mark.parametrize("pending", [False, True])
@pytest.mark.parametrize("uploaded", [False, True])
def test_every_offered_target_passes_check_transition(current, coord, own, pending, uploaded):
    for target in _targets(current, coord=coord, own=own, pending=pending, uploaded=uploaded):
        assert target in ALLOWED[current]
        check_transition(
            current,
            target,
            is_plant_coordinator=coord,
            has_pending_evidence=pending,
            comment="motivo" if requires_comment(current, target) else None,
            actor_is_responsible=own,
            actor_uploaded_any_evidence=uploaded,
            evidences_enabled=True,
        )


def test_requires_comment():
    assert requires_comment(S.EN_REVISION, S.EN_PROGRESO)
    assert requires_comment(S.PENDIENTE, S.CANCELADA)
    assert not requires_comment(S.EN_REVISION, S.COMPLETADA)
    assert not requires_comment(S.PENDIENTE, S.EN_PROGRESO)

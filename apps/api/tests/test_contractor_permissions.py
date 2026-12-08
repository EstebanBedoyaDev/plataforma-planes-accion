"""Permisos del módulo de contratistas (reglas-negocio §11). Puros: actor → resultado esperado."""

from dataclasses import replace

import pytest

from app.domain import permissions as p
from app.domain.contractors import Topic
from app.domain.permissions import Actor, DeptRole, GlobalRole

ADMIN = Actor(GlobalRole.ADMIN)
COORD = Actor(GlobalRole.COORDINADOR_PLANTA)
GERENCIA = Actor(GlobalRole.GERENCIA)
JEFE = Actor(GlobalRole.USUARIO, {1: DeptRole.JEFE})
GESTORA = Actor(GlobalRole.USUARIO, contractor_manager=True)
REV_SSO = Actor(GlobalRole.USUARIO, contractor_reviewer=True, reviewer_topics=frozenset({Topic.SSO}))
REV_LEGAL = Actor(GlobalRole.USUARIO, contractor_reviewer=True, reviewer_topics=frozenset({Topic.LEGAL}))
REV_SIN_TEMA = Actor(GlobalRole.USUARIO, contractor_reviewer=True)
GERENCIA_GESTORA = Actor(GlobalRole.GERENCIA, contractor_manager=True)

ACTORS = {
    "admin": ADMIN,
    "coord": COORD,
    "gerencia": GERENCIA,
    "jefe": JEFE,
    "gestora": GESTORA,
    "rev_sso": REV_SSO,
    "rev_legal": REV_LEGAL,
    "rev_sin_tema": REV_SIN_TEMA,
    "gerencia_gestora": GERENCIA_GESTORA,
}


def _check(fn, expected_true: set[str]):
    for name, actor in ACTORS.items():
        assert fn(actor) is (name in expected_true), name
        assert fn(replace(actor, active=False)) is False, f"{name} inactivo"


def test_who_sees_contractors():
    """Gerencia no ve el módulo salvo que tenga la marca (decisión del 2026-12-07)."""
    _check(
        p.can_view_contractors,
        {"admin", "coord", "gestora", "rev_sso", "rev_legal", "rev_sin_tema", "gerencia_gestora"},
    )


def test_who_edits_contractors():
    _check(p.can_edit_contractors, {"admin", "coord", "gestora", "gerencia_gestora"})


def test_who_reviews_each_topic():
    _check(lambda a: p.can_review_topic(a, Topic.SSO), {"admin", "coord", "rev_sso"})
    _check(lambda a: p.can_review_topic(a, Topic.LEGAL), {"admin", "coord", "rev_legal"})
    _check(lambda a: p.can_review_topic(a, Topic.AMBIENTAL), {"admin", "coord"})


def test_topic_without_the_reviewer_mark_does_not_count():
    """Una asignación que quedara sin la marca de revisor no da permiso."""
    stale = Actor(GlobalRole.USUARIO, reviewer_topics=frozenset({Topic.SSO}))
    assert not p.can_review_topic(stale, Topic.SSO)
    assert not p.can_view_contractors(stale)


def test_who_reviews_anything():
    _check(p.can_review_any_topic, {"admin", "coord", "rev_sso", "rev_legal"})


def test_who_sees_contracts():
    """Aprobador, admin, gestores y revisores del tema Legal."""
    _check(p.can_view_contracts, {"admin", "coord", "gestora", "gerencia_gestora", "rev_legal"})


def test_who_manages_topic_reviewers():
    _check(p.can_manage_topic_reviewers, {"admin", "coord"})


@pytest.mark.parametrize(
    ("actor", "target", "allowed"),
    [
        (ADMIN, GERENCIA, True),
        (ADMIN, JEFE, True),
        (ADMIN, COORD, False),  # ya puede todo: la marca no le agrega nada
        (ADMIN, ADMIN, False),
        (COORD, JEFE, True),
        (COORD, GERENCIA, False),  # solo usuarios sin rol global
        (COORD, COORD, False),
        (GESTORA, JEFE, False),
        (GERENCIA, JEFE, False),
        (replace(ADMIN, active=False), JEFE, False),
    ],
)
def test_who_sets_contractor_marks(actor, target, allowed):
    assert p.can_set_contractor_flags(actor, target) is allowed


@pytest.mark.parametrize(
    ("candidate", "allowed"),
    [
        (REV_SSO, True),
        (REV_SIN_TEMA, True),
        (COORD, True),  # un aprobador puede ser revisor nombrado de un tema (recibe el aviso)
        (ADMIN, False),  # nunca recibe avisos
        (GESTORA, False),
        (GERENCIA, False),
        (replace(REV_SSO, active=False), False),
    ],
)
def test_who_can_be_a_topic_reviewer(candidate, allowed):
    assert p.can_be_topic_reviewer(candidate) is allowed


# ---------- revisión y descarga de documentos (PR 2) ----------


def test_who_reviews_a_submission_of_a_topic():
    _check(lambda a: p.can_review_submission(a, Topic.SSO, actor_took_part=False), {"admin", "coord", "rev_sso"})
    _check(lambda a: p.can_review_submission(a, Topic.LEGAL, actor_took_part=False), {"admin", "coord", "rev_legal"})


def test_nobody_reviews_what_they_submitted_or_uploaded_not_even_an_approver():
    for name, actor in ACTORS.items():
        assert p.can_review_submission(actor, Topic.SSO, actor_took_part=True) is False, name


def test_who_downloads_a_requirement_file():
    _check(
        lambda a: p.can_download_requirement_file(a, Topic.SSO),
        {"admin", "coord", "gestora", "gerencia_gestora", "rev_sso"},
    )
    _check(
        lambda a: p.can_download_requirement_file(a, Topic.LEGAL),
        {"admin", "coord", "gestora", "gerencia_gestora", "rev_legal"},
    )

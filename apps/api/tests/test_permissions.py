"""Permisos por rol (docs/reglas-negocio.md §2.1 y §9). Tablas de casos: actor → resultado esperado."""

from dataclasses import replace

import pytest

from app.domain import permissions as p
from app.domain.condition import Status as S
from app.domain.contractors import Topic
from app.domain.permissions import Actor, DeptRole, GlobalRole
from app.domain.plans import PlanStatus as P
from app.domain.workflow import TransitionError, check_transition

RH, SSO, CAL = 1, 2, 3

ADMIN = Actor(GlobalRole.ADMIN)
ADMIN_CONSULTA_RH = Actor(GlobalRole.ADMIN, {RH: DeptRole.CONSULTA})
COORD = Actor(GlobalRole.COORDINADOR_PLANTA)
GERENCIA = Actor(GlobalRole.GERENCIA)
JEFE_SSO = Actor(GlobalRole.USUARIO, {SSO: DeptRole.JEFE})
CONSULTA_SSO = Actor(GlobalRole.USUARIO, {SSO: DeptRole.CONSULTA})
RESP_SSO = Actor(GlobalRole.USUARIO, {SSO: DeptRole.RESPONSABLE})
SIN_DPTO = Actor(GlobalRole.USUARIO)

ALL_ACTORS = {
    "admin": ADMIN,
    "admin_consulta_rh": ADMIN_CONSULTA_RH,
    "coord": COORD,
    "gerencia": GERENCIA,
    "jefe_sso": JEFE_SSO,
    "consulta_sso": CONSULTA_SSO,
    "resp_sso": RESP_SSO,
    "sin_dpto": SIN_DPTO,
}


# Actúan como Aprobador (decisión del cliente, 2026-12-05): el coordinador de planta y el admin.
APPROVERS = {"admin", "admin_consulta_rh", "coord"}


def cases(expected: dict[str, object]):
    """Una fila por actor de ALL_ACTORS, con su resultado esperado (todos los actores deben aparecer)."""
    assert set(expected) == set(ALL_ACTORS)
    return pytest.mark.parametrize(
        ("actor", "expected"), [(ALL_ACTORS[k], v) for k, v in expected.items()], ids=list(expected)
    )


# ---------- Quién ve qué ----------


@cases(
    {
        "admin": (True, True, True),  # acceso total, como el Aprobador (2026-12-05)
        "admin_consulta_rh": (True, True, True),
        "coord": (True, True, True),
        "gerencia": (True, True, True),
        "jefe_sso": (False, True, False),
        "consulta_sso": (False, True, False),
        "resp_sso": (False, True, False),
        "sin_dpto": (False, False, False),
    }
)
def test_can_view_department(actor, expected):
    assert tuple(p.can_view_department(actor, d) for d in (RH, SSO, CAL)) == expected


# ---------- Planes y acciones ----------


@cases({k: k in APPROVERS for k in ALL_ACTORS})
def test_only_approvers_manage_plans_and_actions(actor, expected):
    assert p.can_manage_plans(actor) is expected


@cases({k: k in APPROVERS for k in ALL_ACTORS})
def test_only_approvers_edit_actions_of_others(actor, expected):
    assert p.can_edit_action(actor, actor_is_responsible=False) is expected


@cases(dict.fromkeys(ALL_ACTORS, False))
def test_nobody_edits_own_action(actor, expected):
    """Las acciones propias del coordinador de planta las gestiona otro coordinador (§2.1)."""
    assert p.can_edit_action(actor, actor_is_responsible=True) is expected


@cases({k: k in APPROVERS for k in ALL_ACTORS})
def test_progress_of_others_only_approvers(actor, expected):
    assert p.can_update_progress(actor, actor_is_responsible=False) is expected


@cases(dict.fromkeys(ALL_ACTORS, True))
def test_responsible_updates_own_progress(actor, expected):
    assert p.can_update_progress(actor, actor_is_responsible=True) is expected


@cases({k: k in APPROVERS for k in ALL_ACTORS})
def test_only_approvers_download_original_file(actor, expected):
    assert p.can_download_original_file(actor) is expected


@cases({k: k == "coord" for k in ALL_ACTORS})
def test_is_plant_coordinator(actor, expected):
    assert p.is_plant_coordinator(actor) is expected


@cases({k: k in APPROVERS for k in ALL_ACTORS})
def test_is_approver(actor, expected):
    """El admin actúa como Aprobador (2026-12-05); el rol `coordinador_planta` no cambia."""
    assert p.is_approver(actor) is expected


@pytest.mark.parametrize(
    ("cur", "tgt"),
    [
        (S.EN_REVISION, S.COMPLETADA),
        (S.EN_REVISION, S.EN_PROGRESO),
        (S.COMPLETADA, S.EN_PROGRESO),
        (S.CANCELADA, S.PENDIENTE),
        (S.EN_PROGRESO, S.CANCELADA),
    ],
    ids=["aprobar", "rechazar", "reabrir", "reactivar", "cancelar"],
)
def test_admin_approves_rejects_cancels_reopens_and_reactivates_like_an_approver(cur, tgt):
    kw = {
        "has_pending_evidence": True,
        "comment": "motivo",
        "actor_is_responsible": False,
        "actor_uploaded_any_evidence": False,
        "evidences_enabled": True,
    }
    check_transition(cur, tgt, is_approver=p.is_approver(ADMIN), **kw)
    with pytest.raises(TransitionError, match="Solo un aprobador"):
        check_transition(cur, tgt, is_approver=p.is_approver(GERENCIA), **kw)
    with pytest.raises(TransitionError, match="Solo un aprobador"):
        check_transition(cur, tgt, is_approver=p.is_approver(replace(ADMIN, active=False)), **kw)


# ---------- Gestión de departamentos, usuarios y roles ----------


@cases({k: k in {"admin", "admin_consulta_rh"} for k in ALL_ACTORS})
def test_only_admin_manages_departments(actor, expected):
    assert p.can_manage_departments(actor) is expected


@cases({k: k in {"admin", "admin_consulta_rh", "coord"} for k in ALL_ACTORS})
def test_can_manage_users(actor, expected):
    assert p.can_manage_users(actor) is expected


TARGETS = {
    "usuario": SIN_DPTO,
    "usuario_resp": RESP_SSO,
    "admin": ADMIN,
    "gerencia": GERENCIA,
    "coord": Actor(GlobalRole.COORDINADOR_PLANTA),
    "usuario_inactivo": Actor(GlobalRole.USUARIO, active=False),
}


@cases(
    {
        "admin": set(TARGETS),
        "admin_consulta_rh": set(TARGETS),
        "coord": {"usuario", "usuario_resp", "usuario_inactivo"},  # nunca admin, gerencia ni otro coordinador
        "gerencia": set(),
        "jefe_sso": set(),
        "consulta_sso": set(),
        "resp_sso": set(),
        "sin_dpto": set(),
    }
)
def test_can_manage_user(actor, expected):
    assert {k for k, t in TARGETS.items() if p.can_manage_user(actor, t)} == expected


def test_plant_coordinator_cannot_manage_itself():
    assert not p.can_manage_user(COORD, COORD)


# Restablecer la contraseña de otro (reglas-negocio §8): quien puede gestionar a esa persona, nunca a sí mismo.
@cases(
    {
        "admin": set(TARGETS),
        "admin_consulta_rh": set(TARGETS),
        "coord": {"usuario", "usuario_resp", "usuario_inactivo"},  # nunca admin, gerencia ni otro aprobador
        "gerencia": set(),
        "jefe_sso": set(),
        "consulta_sso": set(),
        "resp_sso": set(),
        "sin_dpto": set(),
    }
)
def test_can_reset_password(actor, expected):
    assert {k for k, t in TARGETS.items() if p.can_reset_password(actor, t, is_self=False)} == expected


@pytest.mark.parametrize("actor", [ADMIN, COORD, RESP_SSO])
def test_nobody_resets_their_own_password(actor):
    assert not p.can_reset_password(actor, actor, is_self=True)


def test_inactive_actor_cannot_reset_passwords():
    assert not p.can_reset_password(replace(ADMIN, active=False), SIN_DPTO, is_self=False)


ALL_DEPT_ROLES = set(DeptRole)
ALL_GLOBAL_ROLES = set(GlobalRole)


@cases(
    {
        "admin": (ALL_GLOBAL_ROLES, ALL_DEPT_ROLES),
        "admin_consulta_rh": (ALL_GLOBAL_ROLES, ALL_DEPT_ROLES),
        "coord": (set(), {DeptRole.RESPONSABLE, DeptRole.JEFE, DeptRole.CONSULTA}),
        "gerencia": (set(), set()),
        "jefe_sso": (set(), set()),
        "consulta_sso": (set(), set()),
        "resp_sso": (set(), set()),
        "sin_dpto": (set(), set()),
    }
)
def test_assignable_roles(actor, expected):
    assert (p.assignable_global_roles(actor), p.assignable_dept_roles(actor)) == expected


@pytest.mark.parametrize(
    "role", [GlobalRole.COORDINADOR_PLANTA, GlobalRole.GERENCIA, GlobalRole.ADMIN, GlobalRole.USUARIO]
)
def test_coordinator_cannot_assign_global_roles(role):
    assert not p.can_assign_global_role(COORD, role)
    assert p.can_assign_global_role(ADMIN, role)


@pytest.mark.parametrize("role", list(DeptRole))
def test_coordinator_assigns_department_roles(role):
    assert p.can_assign_dept_role(COORD, role)
    assert p.can_assign_dept_role(ADMIN, role)
    assert not p.can_assign_dept_role(GERENCIA, role)
    assert not p.can_assign_dept_role(JEFE_SSO, role)


# ---------- Quién puede ser responsable ----------


@cases(
    {
        "admin": (False, False),
        "admin_consulta_rh": (False, False),  # el admin nunca, aunque tenga membresía de soporte
        "coord": (True, True),  # sin pertenecer al departamento
        "gerencia": (False, False),
        "jefe_sso": (False, True),
        "consulta_sso": (False, True),
        "resp_sso": (False, True),
        "sin_dpto": (False, False),
    }
)
def test_can_be_responsible(actor, expected):
    assert (p.can_be_responsible(actor, RH), p.can_be_responsible(actor, SSO)) == expected


@pytest.mark.parametrize("role", list(DeptRole))
def test_admin_is_never_responsible_whatever_its_membership(role):
    admin = Actor(GlobalRole.ADMIN, {SSO: role})
    assert not p.can_be_responsible(admin, SSO)
    assert p.can_view_department(admin, SSO)  # la membresía sí le da lectura


def test_plant_coordinator_can_be_responsible_without_membership():
    assert COORD.memberships == {}
    assert p.can_be_responsible(COORD, CAL)


# ---------- Quién crea acciones (§2.1, decidido) ----------


@cases(
    {
        "admin": (True, True),  # como el Aprobador (2026-12-05)
        "admin_consulta_rh": (True, True),
        "coord": (True, True),  # en cualquier departamento
        "gerencia": (False, False),
        "jefe_sso": (False, True),  # solo en el suyo
        "consulta_sso": (False, False),
        "resp_sso": (False, False),
        "sin_dpto": (False, False),
    }
)
def test_can_create_action(actor, expected):
    assert (p.can_create_action(actor, RH), p.can_create_action(actor, SSO)) == expected


@pytest.mark.parametrize("role", list(DeptRole))
def test_admin_creates_actions_whatever_its_membership(role):
    assert p.can_create_action(Actor(GlobalRole.ADMIN, {SSO: role}), SSO)
    assert p.can_create_action(Actor(GlobalRole.ADMIN, {SSO: role}), RH)


@cases(
    {
        "admin": (False, False),
        "admin_consulta_rh": (False, False),
        "coord": (False, False),  # sus acciones las gestiona otro aprobador
        "gerencia": (False, False),
        "jefe_sso": (False, True),  # el jefe puede ser responsable de sus propias acciones (2026-11-24)
        "consulta_sso": (False, False),
        "resp_sso": (False, False),
        "sin_dpto": (False, False),
    }
)
def test_can_self_assign_only_jefe_of_the_department(actor, expected):
    assert (p.can_self_assign(actor, RH), p.can_self_assign(actor, SSO)) == expected


def test_admin_or_inactive_jefe_never_self_assigns():
    assert not p.can_self_assign(Actor(GlobalRole.ADMIN, {SSO: DeptRole.JEFE}), SSO)
    assert not p.can_self_assign(replace(JEFE_SSO, active=False), SSO)
    assert not p.can_self_assign(Actor(GlobalRole.COORDINADOR_PLANTA, {SSO: DeptRole.JEFE}), SSO)


@cases({k: k not in APPROVERS for k in ALL_ACTORS})
def test_responsible_required_on_create_for_whoever_cannot_edit_later(actor, expected):
    """Quien no podrá editar la acción (el jefe) debe asignar el responsable al crearla; el aprobador no (§2.1)."""
    assert p.must_assign_responsible_on_create(actor) is expected
    assert expected is not p.can_edit_action(actor, actor_is_responsible=False)


# ---------- Actor inactivo: nada ----------

BOOL_CHECKS = {
    "can_export_contractors": p.can_export_contractors,
    "can_download_dossier": p.can_download_dossier,
    "is_plant_coordinator": p.is_plant_coordinator,
    "is_approver": p.is_approver,
    "can_view_department": lambda a: p.can_view_department(a, SSO),
    "can_manage_plans": p.can_manage_plans,
    "can_manage_departments": p.can_manage_departments,
    "can_manage_users": p.can_manage_users,
    "can_manage_user": lambda a: p.can_manage_user(a, SIN_DPTO),
    "can_reset_password": lambda a: p.can_reset_password(a, SIN_DPTO, is_self=False),
    "can_deactivate_user": lambda a: p.can_deactivate_user(a, SIN_DPTO, is_self=False),
    "can_assign_global_role": lambda a: p.can_assign_global_role(a, GlobalRole.USUARIO),
    "can_assign_dept_role": lambda a: p.can_assign_dept_role(a, DeptRole.RESPONSABLE),
    "can_be_responsible": lambda a: p.can_be_responsible(a, SSO),
    "can_create_action": lambda a: p.can_create_action(a, SSO),
    "can_self_assign": lambda a: p.can_self_assign(a, SSO),
    "can_download_original_file": p.can_download_original_file,
    "can_view_any_department": p.can_view_any_department,
    "can_view_all_departments": p.can_view_all_departments,
    "can_edit_action": lambda a: p.can_edit_action(a, actor_is_responsible=False),
    "can_update_progress": lambda a: p.can_update_progress(a, actor_is_responsible=True),
    "can_upload_evidence": lambda a: p.can_upload_evidence(
        a, department_id=SSO, actor_is_responsible=True, action_status=S.EN_PROGRESO, plan_status=P.ACTIVO
    ),
    "can_download_evidence": lambda a: p.can_download_evidence(
        a, department_id=SSO, actor_is_responsible=False, actor_is_uploader=False
    ),
    "can_view_completion_note": lambda a: p.can_view_completion_note(a, department_id=SSO, actor_is_responsible=True),
    "can_withdraw_evidence": lambda a: p.can_withdraw_evidence(
        a,
        department_id=SSO,
        actor_is_uploader=True,
        review_status="pendiente",
        action_status=S.EN_PROGRESO,
        plan_status=P.ACTIVO,
    ),
    # Contratistas (§11)
    "can_view_contractors": p.can_view_contractors,
    "can_edit_contractors": p.can_edit_contractors,
    "can_review_topic": lambda a: p.can_review_topic(a, Topic.SSO),
    "can_review_any_topic": p.can_review_any_topic,
    "can_view_contracts": p.can_view_contracts,
    "can_manage_topic_reviewers": p.can_manage_topic_reviewers,
    "can_set_contractor_flags": lambda a: p.can_set_contractor_flags(a, Actor(GlobalRole.USUARIO)),
    "can_be_topic_reviewer": p.can_be_topic_reviewer,
    "can_review_submission": lambda a: p.can_review_submission(a, Topic.SSO, actor_took_part=False),
    "can_download_requirement_file": lambda a: p.can_download_requirement_file(a, Topic.SSO),
    # Alerta de correos (2026-12-08)
    "can_view_mail_health": p.can_view_mail_health,
    "can_reopen_requirement": lambda a: p.can_reopen_requirement(a, actor_took_part=False),
    # Quitar lo subido por error (fase 11)
    "can_withdraw_requirement": lambda a: p.can_withdraw_requirement(a, actor_is_author=True),
    "can_review_contractors_on_home": p.can_review_contractors_on_home,
}
STRONG_ACTORS = {
    "admin": Actor(GlobalRole.ADMIN, {SSO: DeptRole.JEFE}),
    "coord": Actor(GlobalRole.COORDINADOR_PLANTA, {SSO: DeptRole.JEFE}),
    "gerencia": GERENCIA,
    "jefe_sso": JEFE_SSO,
}


@pytest.mark.parametrize("actor_name", list(STRONG_ACTORS))
@pytest.mark.parametrize("check", list(BOOL_CHECKS))
def test_inactive_actor_has_no_permissions(actor_name, check):
    actor = STRONG_ACTORS[actor_name]
    inactive = replace(actor, active=False)
    assert BOOL_CHECKS[check](inactive) is False


@pytest.mark.parametrize("actor_name", list(STRONG_ACTORS))
def test_inactive_actor_assigns_no_roles(actor_name):
    inactive = replace(STRONG_ACTORS[actor_name], active=False)
    assert p.assignable_global_roles(inactive) == set()
    assert p.assignable_dept_roles(inactive) == set()


def test_inactive_checks_cover_every_public_function():
    public = {n for n in dir(p) if n.startswith(("is_", "can_"))}
    assert public == set(BOOL_CHECKS)


def test_the_strong_actors_do_have_permissions_when_active():
    """Control: sin esto, el test de inactivos pasaría también con funciones que siempre devuelven False."""
    for check in BOOL_CHECKS.values():
        assert any(check(a) for a in STRONG_ACTORS.values())


def test_can_deactivate_user_never_self():
    admin, coord = Actor(GlobalRole.ADMIN), Actor(GlobalRole.COORDINADOR_PLANTA)
    usuario = Actor(GlobalRole.USUARIO)
    assert p.can_deactivate_user(admin, usuario, is_self=False)
    assert not p.can_deactivate_user(admin, admin, is_self=True)
    assert p.can_deactivate_user(coord, usuario, is_self=False)
    assert not p.can_deactivate_user(coord, admin, is_self=False)


# ---------- Menú "Planes" ----------


@cases(
    {
        "admin": True,  # acceso total (2026-12-05), sin membresías
        "admin_consulta_rh": True,
        "coord": True,
        "gerencia": True,
        "jefe_sso": True,
        "consulta_sso": True,
        "resp_sso": True,
        "sin_dpto": False,
    }
)
def test_can_view_any_department(actor, expected):
    assert p.can_view_any_department(actor) is expected
    assert p.can_view_any_department(replace(actor, active=False)) is False


# ---------- Total de planta en indicadores (§4) ----------


@cases(
    {
        "admin": True,
        "admin_consulta_rh": True,
        "coord": True,
        "gerencia": True,
        "jefe_sso": False,
        "consulta_sso": False,
        "resp_sso": False,
        "sin_dpto": False,
    }
)
def test_can_view_all_departments(actor, expected):
    assert p.can_view_all_departments(actor) is expected
    if expected:  # quien ve el total de planta ve cada departamento
        assert all(p.can_view_department(actor, d) for d in (RH, SSO, CAL))


# ---------- Evidencias (§2.4) ----------

OPEN_FOR_EVIDENCE = (S.PENDIENTE, S.EN_PROGRESO)


@pytest.mark.parametrize("plan_status", list(P))
@pytest.mark.parametrize("action_status", list(S))
def test_only_the_responsible_uploads_while_open_in_an_active_plan(action_status, plan_status):
    expected = action_status in OPEN_FOR_EVIDENCE and plan_status == P.ACTIVO
    for actor in (RESP_SSO, JEFE_SSO, COORD):  # el coordinador, cuando es el responsable
        assert (
            p.can_upload_evidence(
                actor,
                department_id=SSO,
                actor_is_responsible=True,
                action_status=action_status,
                plan_status=plan_status,
            )
            is expected
        )


@cases(dict.fromkeys(ALL_ACTORS, False))
def test_nobody_uploads_to_someone_elses_action(actor, expected):
    """Ni el aprobador ni el jefe suben evidencia de una acción de otro."""
    assert (
        p.can_upload_evidence(
            actor, department_id=SSO, actor_is_responsible=False, action_status=S.EN_PROGRESO, plan_status=P.ACTIVO
        )
        is expected
    )


@cases(
    {
        "admin": True,  # como el Aprobador (2026-12-05)
        "admin_consulta_rh": True,
        "coord": True,
        "gerencia": True,  # abre las evidencias como el jefe (cliente, 2026-11-16; §2.4)
        "jefe_sso": True,
        "consulta_sso": False,
        "resp_sso": False,  # miembro, pero no es el responsable ni la subió
        "sin_dpto": False,
    }
)
def test_who_downloads_an_evidence_by_role(actor, expected):
    assert p.can_download_evidence(actor, department_id=SSO, actor_is_responsible=False, actor_is_uploader=False) is (
        expected
    )


def test_responsible_and_uploader_download_while_they_see_the_department():
    for flags in (
        {"actor_is_responsible": True, "actor_is_uploader": False},
        {"actor_is_responsible": False, "actor_is_uploader": True},
    ):
        assert p.can_download_evidence(RESP_SSO, department_id=SSO, **flags)
        assert p.can_download_evidence(CONSULTA_SSO, department_id=SSO, **flags)
        # Perdió la membresía (p. ej. acción cerrada y luego lo sacaron del departamento): ya no descarga.
        assert not p.can_download_evidence(SIN_DPTO, department_id=SSO, **flags)
        assert not p.can_download_evidence(RESP_SSO, department_id=RH, **flags)


@pytest.mark.parametrize("role", list(DeptRole))
def test_admin_downloads_evidence_and_sees_the_note_but_never_uploads_or_withdraws(role):
    """Acceso total (2026-12-05), pero el admin no es responsable: no sube ni retira evidencias."""
    for admin in (ADMIN, Actor(GlobalRole.ADMIN, {SSO: role})):
        assert p.can_download_evidence(admin, department_id=SSO, actor_is_responsible=False, actor_is_uploader=False)
        assert p.can_view_completion_note(admin, department_id=CAL, actor_is_responsible=False)
        open_ = {"action_status": S.EN_PROGRESO, "plan_status": P.ACTIVO}
        assert not p.can_upload_evidence(admin, department_id=SSO, actor_is_responsible=True, **open_)
        kw = {"review_status": "pendiente", **open_}
        assert not p.can_withdraw_evidence(admin, department_id=SSO, actor_is_uploader=True, **kw)


@pytest.mark.parametrize("plan_status", list(P))
@pytest.mark.parametrize("action_status", list(S))
@pytest.mark.parametrize("review_status", ["pendiente", "aprobada", "rechazada"])
def test_uploader_withdraws_only_pending_evidence_before_review(review_status, action_status, plan_status):
    expected = review_status == "pendiente" and action_status in OPEN_FOR_EVIDENCE and plan_status == P.ACTIVO
    kw = {"review_status": review_status, "action_status": action_status, "plan_status": plan_status}
    assert p.can_withdraw_evidence(RESP_SSO, department_id=SSO, actor_is_uploader=True, **kw) is expected


@cases(dict.fromkeys(ALL_ACTORS, False))
def test_only_the_uploader_withdraws(actor, expected):
    kw = {"review_status": "pendiente", "action_status": S.EN_PROGRESO, "plan_status": P.ACTIVO}
    assert p.can_withdraw_evidence(actor, department_id=SSO, actor_is_uploader=False, **kw) is expected


def test_uploader_who_no_longer_sees_the_department_does_not_withdraw():
    kw = {"review_status": "pendiente", "action_status": S.EN_PROGRESO, "plan_status": P.ACTIVO}
    assert not p.can_withdraw_evidence(SIN_DPTO, department_id=SSO, actor_is_uploader=True, **kw)

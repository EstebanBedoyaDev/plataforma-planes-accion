"""Servicio de usuarios: permisos (permissions.py), guardas, audit_log y revocación de sesiones."""

import json

import pytest
from sqlalchemy import select

from app.config import utcnow
from app.domain.condition import Status
from app.domain.permissions import DeptRole, GlobalRole
from app.models import AuditLog, User, UserInvitation, UserSession
from app.services import users as svc
from app.services.errors import Conflict, Forbidden, Invalid
from app.services.sessions import start_session
from tests import factories as f


def _audit(db, event: str) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.event == event)))


def _open_sessions(db, user: User) -> int:
    db.expire_all()
    return len(
        db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))).all()
    )


@pytest.fixture
def org(db):
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    return {
        "rh": rh,
        "sso": sso,
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "resp": f.user(db, memberships={sso: "responsable"}),
    }


# ---------- alta por invitación ----------


def test_create_user_without_password_and_with_invitation(db, org):
    user, token, expires_at = svc.create_user(
        db,
        org["coord"],
        email="  Nueva@Example.com ",
        full_name="Persona Nueva",
        global_role=GlobalRole.USUARIO,
        memberships={org["sso"].id: DeptRole.RESPONSABLE},
    )
    assert user.email == "nueva@example.com"
    assert user.password_hash is None
    assert {m.department_id: m.role for m in user.memberships} == {org["sso"].id: "responsable"}
    inv = db.scalars(select(UserInvitation)).one()
    assert inv.user_id == user.id and inv.created_by == org["coord"].id
    assert inv.token_hash != token and token not in inv.token_hash
    assert expires_at == inv.expires_at

    [created] = [log for log in _audit(db, "create") if log.entity == "user"]
    [invited] = [log for log in _audit(db, "create") if log.entity == "user_invitation"]
    assert (invited.entity_id, invited.diff["user_id"]) == (inv.id, user.id)
    assert created.user_id == org["coord"].id
    assert created.diff["global_role"] == [None, "usuario"]
    assert created.diff["departamentos"] == [{}, {str(org["sso"].id): "responsable"}]
    dump = json.dumps([log.diff for log in db.scalars(select(AuditLog))], ensure_ascii=False)
    assert token not in dump and inv.token_hash not in dump


@pytest.mark.parametrize("role", [GlobalRole.ADMIN, GlobalRole.GERENCIA, GlobalRole.COORDINADOR_PLANTA])
def test_coordinator_cannot_create_global_roles(db, org, role):
    with pytest.raises(Forbidden):
        svc.create_user(db, org["coord"], email="x@example.com", full_name="X", global_role=role, memberships={})
    assert db.scalar(select(User).where(User.email == "x@example.com")) is None


@pytest.mark.parametrize("role", list(GlobalRole))
def test_admin_creates_any_global_role(db, org, role):
    user, _, _ = svc.create_user(
        db, org["admin"], email="x@example.com", full_name="X", global_role=role, memberships={}
    )
    assert user.global_role == role


def test_create_rejects_duplicate_email_inactive_department_and_bad_email(db, org):
    closed = f.dept(db, "CAL", active=False)
    with pytest.raises(Conflict):
        svc.create_user(
            db, org["admin"], email=org["resp"].email.upper(), full_name="X", global_role="usuario", memberships={}
        )
    with pytest.raises(Invalid):
        svc.create_user(
            db, org["admin"], email="x@example.com", full_name="X", global_role="usuario",
            memberships={closed.id: DeptRole.CONSULTA},
        )  # fmt: skip
    with pytest.raises(Invalid):
        svc.create_user(db, org["admin"], email="no-es-correo", full_name="X", global_role="usuario", memberships={})


# ---------- cambios de rol y membresías ----------


def test_role_change_audits_diff_and_revokes_sessions(db, org):
    target = org["resp"]
    start_session(db, target, utcnow())
    db.commit()
    svc.update_user(db, org["admin"], target, global_role=GlobalRole.GERENCIA)
    assert target.global_role == "gerencia"
    [log] = _audit(db, "role_change")
    assert (log.entity_id, log.user_id, log.diff) == (
        target.id,
        org["admin"].id,
        {"global_role": ["usuario", "gerencia"]},
    )
    [revoked] = _audit(db, "sessions_revoked")
    assert revoked.diff == {"sesiones": 1, "motivo": "cambio_rol"}
    assert _open_sessions(db, target) == 0


def test_coordinator_cannot_change_global_roles_nor_edit_admins(db, org):
    with pytest.raises(Forbidden):
        svc.update_user(db, org["coord"], org["resp"], global_role=GlobalRole.GERENCIA)
    with pytest.raises(Forbidden):
        svc.update_user(db, org["coord"], org["admin"], full_name="Otro nombre")
    other_coord = f.user(db, "coordinador_planta")
    with pytest.raises(Forbidden):
        svc.deactivate(db, org["coord"], other_coord)


def test_name_change_does_not_revoke_sessions(db, org):
    svc.update_user(db, org["coord"], org["resp"], full_name="Nombre Corregido")
    [log] = _audit(db, "update")
    assert log.diff["full_name"][1] == "Nombre Corregido"
    assert _audit(db, "sessions_revoked") == []


def test_memberships_change_audits_and_revokes(db, org):
    target = org["resp"]
    start_session(db, target, utcnow())
    db.commit()
    svc.set_memberships(db, org["coord"], target, {org["rh"].id: DeptRole.JEFE, org["sso"].id: DeptRole.RESPONSABLE})
    [log] = _audit(db, "memberships_change")
    assert log.diff == {
        "departamentos": [
            {str(org["sso"].id): "responsable"},
            {str(org["rh"].id): "jefe", str(org["sso"].id): "responsable"},
        ]
    }
    [revoked] = _audit(db, "sessions_revoked")
    assert revoked.diff["motivo"] == "cambio_departamentos"


def test_unchanged_memberships_record_nothing(db, org):
    svc.set_memberships(db, org["coord"], org["resp"], {org["sso"].id: DeptRole.RESPONSABLE})
    assert _audit(db, "memberships_change") == [] and _audit(db, "sessions_revoked") == []


def test_gerencia_and_department_roles_cannot_manage(db, org):
    jefe = f.user(db, memberships={org["sso"]: "jefe"})
    for actor in (f.user(db, "gerencia"), jefe, org["resp"]):
        with pytest.raises(Forbidden):
            svc.set_memberships(db, actor, org["resp"], {})
        with pytest.raises(Forbidden):
            svc.create_user(db, actor, email="x@example.com", full_name="X", global_role="usuario", memberships={})


# ---------- guardas: último admin y autodesactivación ----------


def test_last_admin_guard(db, org):
    """En secuencia, solo otro admin activo desactiva a un admin, así que el objetivo nunca es el último. La
    guarda cubre la carrera (dos admins se desactivan a la vez): la segunda transacción ve un solo admin."""
    with pytest.raises(Conflict, match="último administrador activo"):
        svc.ensure_not_last_admin(db, org["admin"])
    svc.ensure_not_last_admin(db, org["resp"])  # no es admin: no aplica
    f.user(db, "admin")
    svc.ensure_not_last_admin(db, org["admin"])


def test_last_active_admin_cannot_be_demoted(db, org):
    other_admin = f.user(db, "admin")
    # con dos admins activos sí se puede desactivar a uno
    svc.deactivate(db, other_admin, org["admin"])
    assert org["admin"].active is False
    # ahora other_admin es el último: no se degrada (ni a sí mismo)
    with pytest.raises(Conflict, match="último administrador activo"):
        svc.update_user(db, other_admin, other_admin, global_role=GlobalRole.USUARIO)
    assert other_admin.global_role == "admin"


def test_inactive_admins_do_not_count(db, org):
    f.user(db, "admin", active=False)  # un admin inactivo no cuenta
    second = f.user(db, "admin")
    svc.update_user(db, second, org["admin"], global_role=GlobalRole.GERENCIA)  # quedan: second
    with pytest.raises(Conflict, match="último administrador activo"):
        svc.update_user(db, second, second, global_role=GlobalRole.GERENCIA)


def test_nobody_deactivates_themselves(db, org):
    f.user(db, "admin")  # no es el último admin: la guarda que salta es la de autodesactivación
    with pytest.raises(Conflict, match="ti mismo"):
        svc.deactivate(db, org["admin"], org["admin"])
    assert org["admin"].active is True


def test_deactivate_and_reactivate_audit_and_revoke(db, org):
    target = org["resp"]
    start_session(db, target, utcnow())
    db.commit()
    svc.deactivate(db, org["coord"], target)
    assert _open_sessions(db, target) == 0
    [log] = _audit(db, "deactivate")
    assert log.diff == {"active": [True, False]} and log.user_id == org["coord"].id
    svc.reactivate(db, org["coord"], target)
    assert target.active is True
    [log] = _audit(db, "reactivate")
    assert log.diff == {"active": [False, True]}
    assert [r.diff["motivo"] for r in _audit(db, "sessions_revoked")] == ["desactivacion", "reactivacion"]


def test_deactivation_revokes_pending_invitations(db, org):
    user, _, _ = svc.create_user(
        db, org["admin"], email="x@example.com", full_name="X", global_role="usuario", memberships={}
    )
    svc.deactivate(db, org["admin"], user)
    db.expire_all()
    assert db.scalars(select(UserInvitation)).one().revoked_at is not None
    [log] = _audit(db, "deactivate")
    assert log.diff == {"active": [True, False], "invitaciones_revocadas": 1}


def test_email_taken_concurrently_on_update_is_conflict(db, org, monkeypatch):
    """Otro proceso toma el correo entre la comprobación y el commit: 409, no 500."""
    taken = org["coord"].email
    monkeypatch.setattr(svc, "_valid_email", lambda *_, **__: taken)
    with pytest.raises(Conflict, match="Ya existe un usuario"):
        svc.update_user(db, org["admin"], org["resp"], email="libre@example.com")


# ---------- guarda: responsable de acciones abiertas ----------


@pytest.mark.parametrize("status", [Status.PENDIENTE, Status.EN_PROGRESO, Status.EN_REVISION])
def test_cannot_deactivate_responsible_of_open_actions(db, org, status):
    a = f.action(db, org["sso"], org["resp"], status)
    with pytest.raises(Conflict) as e:
        svc.deactivate(db, org["coord"], org["resp"])
    assert "acciones abiertas" in e.value.mensaje
    assert e.value.acciones == [{"id": a.id, "plan_id": a.plan_id, "plan": "Plan SSO", "seq": a.seq}]
    db.expire_all()
    assert db.get(User, org["resp"].id).active is True
    assert _audit(db, "deactivate") == []


@pytest.mark.parametrize("status", [Status.COMPLETADA, Status.CANCELADA])
def test_closed_actions_do_not_block(db, org, status):
    f.action(db, org["sso"], org["resp"], status)
    svc.deactivate(db, org["coord"], org["resp"])
    assert org["resp"].active is False


def test_cannot_remove_membership_of_department_with_open_actions(db, org):
    f.action(db, org["sso"], org["resp"])
    with pytest.raises(Conflict) as e:
        svc.set_memberships(db, org["coord"], org["resp"], {org["rh"].id: DeptRole.RESPONSABLE})
    assert len(e.value.acciones) == 1
    # cambiar el rol dentro del mismo departamento sí se puede: sigue perteneciendo
    svc.set_memberships(db, org["coord"], org["resp"], {org["sso"].id: DeptRole.CONSULTA})


def test_cannot_promote_to_admin_a_responsible_of_open_actions(db, org):
    f.action(db, org["sso"], org["resp"])
    with pytest.raises(Conflict):
        svc.update_user(db, org["admin"], org["resp"], global_role=GlobalRole.ADMIN)
    svc.update_user(db, org["admin"], org["resp"], global_role=GlobalRole.GERENCIA)  # gerencia sí (es miembro)


def test_demoted_coordinator_cannot_keep_actions_outside_its_departments(db, org):
    coord2 = f.user(db, "coordinador_planta")
    f.action(db, org["rh"], coord2)  # responsable en RH sin pertenecer
    with pytest.raises(Conflict):
        svc.update_user(db, org["admin"], coord2, global_role=GlobalRole.USUARIO)
    svc.set_memberships(db, org["admin"], coord2, {org["rh"].id: DeptRole.RESPONSABLE})
    svc.update_user(db, org["admin"], coord2, global_role=GlobalRole.USUARIO)  # ahora sí


# ---------- reemitir invitación ----------


def test_reissue_invitation_revokes_previous_only_without_password(db, org):
    user, first, _ = svc.create_user(
        db, org["admin"], email="x@example.com", full_name="X", global_role="usuario", memberships={}
    )
    second, _ = svc.reissue_invitation(db, org["coord"], user)
    assert second != first
    db.expire_all()
    invs = db.scalars(select(UserInvitation).order_by(UserInvitation.id)).all()
    assert [i.revoked_at is not None for i in invs] == [True, False]
    assert [log.diff["revocadas"] for log in _audit(db, "create") if log.entity == "user_invitation"] == [0, 1]
    with pytest.raises(Conflict, match="ya tiene contraseña"):
        svc.reissue_invitation(db, org["admin"], org["resp"])

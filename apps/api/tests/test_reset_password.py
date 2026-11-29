"""Restablecer la contraseña de otra persona desde Usuarios (reglas-negocio §8): quien puede gestionarla
(can_manage_user), nunca a sí mismo. Borra el hash, revoca todas sus sesiones y emite un enlace de invitación nuevo
de un solo uso (mismo flujo que /invitacion). Comentario obligatorio en audit_log; nunca el token ni hashes."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, User, UserInvitation
from app.security import hash_password
from app.services import invitations
from tests import factories as f

OLD = "contraseña-olvidada-123"
NEW = "contraseña-recuperada-456"
REASON = "La persona olvidó su contraseña (prueba)"


def _url(user_id: int) -> str:
    return f"/api/v1/users/{user_id}/restablecer-contrasena"


@pytest.fixture
def staff(db):
    sso = f.dept(db, "SSO")
    admin = f.user(db, "admin")
    coord = f.user(db, "coordinador_planta")
    target = f.user(db, "usuario", {sso: "responsable"})
    target.password_hash = hash_password(OLD)
    db.commit()
    return admin, coord, target


def _token(link: str) -> str:
    return link.split("#", 1)[1]


def _login(user: User, password: str):
    return TestClient(app).post("/api/v1/auth/login", json={"email": user.email, "password": password})


@pytest.mark.parametrize("who", ["admin", "coord"])
def test_reset_clears_password_revokes_sessions_and_issues_a_new_link(db, staff, login_as, who):
    admin, coord, target = staff
    actor = admin if who == "admin" else coord
    old_link_token, _ = invitations.issue(db, target, actor_id=admin.id)  # un enlace anterior: debe quedar revocado
    db.commit()
    their_session = login_as(target)

    r = login_as(actor).post(_url(target.id), json={"comentario": REASON})
    assert r.status_code == 200, r.text
    token = _token(r.json()["enlace_invitacion"])

    db.expire_all()
    assert db.get(User, target.id).password_hash is None
    assert their_session.get("/api/v1/auth/me").status_code == 401  # todas sus sesiones, cerradas
    assert _login(target, OLD).status_code == 401  # la vieja ya no entra
    pending = list(
        db.scalars(
            select(UserInvitation).where(UserInvitation.user_id == target.id, UserInvitation.revoked_at.is_(None))
        )
    )
    assert len(pending) == 1  # solo el enlace nuevo
    # El enlace anterior no sirve; el nuevo sí, una sola vez, por el flujo de siempre
    accept = TestClient(app).post
    assert accept("/api/v1/invitations/accept", json={"token": old_link_token, "password": NEW}).status_code == 400
    assert accept("/api/v1/invitations/accept", json={"token": token, "password": NEW}).status_code == 204
    assert accept("/api/v1/invitations/accept", json={"token": token, "password": NEW}).status_code == 400
    assert _login(target, NEW).status_code == 200


def test_reset_audit_has_the_comment_and_no_token(db, staff, login_as):
    admin, _, target = staff
    login_as(target)
    r = login_as(admin).post(_url(target.id), json={"comentario": f"  {REASON}  "})
    token = _token(r.json()["enlace_invitacion"])
    (reset,) = db.scalars(select(AuditLog).where(AuditLog.event == "password_reset"))
    assert (reset.entity, reset.entity_id, reset.user_id) == ("user", target.id, admin.id)
    assert reset.diff == {"comentario": REASON}
    (revoked,) = db.scalars(
        select(AuditLog).where(AuditLog.event == "sessions_revoked", AuditLog.entity_id == target.id)
    )
    assert revoked.diff == {"sesiones": 1, "motivo": "restablecer_contrasena"}
    dumped = json.dumps([a.diff for a in db.scalars(select(AuditLog))], ensure_ascii=False)
    assert token not in dumped and OLD not in dumped


@pytest.mark.parametrize("target_role", ["admin", "coordinador_planta", "gerencia"])
def test_approver_cannot_reset_global_roles(db, staff, login_as, target_role):
    _, coord, _ = staff
    other = f.user(db, target_role)
    # un admin ni siquiera existe para quien no es admin (404); los demás roles globales, 403
    expected = 404 if target_role == "admin" else 403
    assert login_as(coord).post(_url(other.id), json={"comentario": REASON}).status_code == expected


@pytest.mark.parametrize("role", ["gerencia", "usuario"])
def test_others_cannot_reset(db, staff, login_as, role):
    _, _, target = staff
    assert login_as(f.user(db, role)).post(_url(target.id), json={"comentario": REASON}).status_code == 403


def test_nobody_resets_their_own_password(db, staff, login_as):
    admin, _, _ = staff
    r = login_as(admin).post(_url(admin.id), json={"comentario": REASON})
    assert r.status_code == 409
    assert "Cambiar mi contraseña" in r.json()["detail"]
    db.expire_all()
    assert db.get(User, admin.id).password_hash is not None


def test_inactive_user_is_rejected(db, staff, login_as):
    admin, _, target = staff
    target.active = False
    db.commit()
    assert login_as(admin).post(_url(target.id), json={"comentario": REASON}).status_code == 409


def test_user_without_password_uses_the_regular_link(db, staff, login_as):
    admin, _, target = staff
    target.password_hash = None
    db.commit()
    r = login_as(admin).post(_url(target.id), json={"comentario": REASON})
    assert r.status_code == 409
    assert "Reemitir invitación" in r.json()["detail"]


@pytest.mark.parametrize("comentario", ["", "   "])
def test_comment_is_required(db, staff, login_as, comentario):
    admin, _, target = staff
    r = login_as(admin).post(_url(target.id), json={"comentario": comentario})
    assert r.status_code == 422
    assert r.json()["errores"][0]["campo"] == "comentario"
    db.expire_all()
    assert db.get(User, target.id).password_hash is not None


def test_users_list_says_who_can_be_reset(db, staff, login_as):
    admin, coord, target = staff
    pending = f.user(db, "usuario")
    pending.password_hash = None
    inactive = f.user(db, "usuario", active=False)
    db.commit()
    rows = {u["id"]: u["contrasena_restablecible"] for u in login_as(coord).get("/api/v1/users").json()}
    assert rows[target.id] is True
    assert rows[coord.id] is False  # uno mismo
    assert admin.id not in rows  # las cuentas de administrador no le llegan al aprobador
    assert rows[pending.id] is False  # sin contraseña: «Reemitir invitación»
    assert rows[inactive.id] is False

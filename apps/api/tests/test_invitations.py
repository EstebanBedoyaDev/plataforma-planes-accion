"""Invitaciones: enlace de un solo uso, vence en 72 h, en BD solo el hash del token."""

import hashlib
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from freezegun import freeze_time
from sqlalchemy import select

from app.config import get_settings
from app.main import app
from app.models import AuditLog, UserInvitation
from app.services import users as svc
from tests import factories as f

NOW = "2026-10-11 14:00:00"  # UTC
PASSWORD = "una-contraseña-nueva-123"
INVALID = "El enlace de invitación no es válido o ya venció"


@pytest.fixture
def invited(db):
    admin = f.user(db, "admin")
    with freeze_time(NOW):
        user, token, _ = svc.create_user(
            db, admin, email="nueva@example.com", full_name="Persona Nueva", global_role="usuario", memberships={}
        )
    return admin, user, token


def _accept(token: str, password: str = PASSWORD):
    return TestClient(app).post("/api/v1/invitations/accept", json={"token": token, "password": password})


def _login(password: str = PASSWORD):
    return TestClient(app).post("/api/v1/auth/login", json={"email": "nueva@example.com", "password": password})


def test_only_sha256_of_token_is_stored(db, invited):
    _, _, token = invited
    inv = db.scalars(select(UserInvitation)).one()
    assert inv.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert len(token) >= 40  # token_urlsafe(32)


def test_link_uses_public_url_and_fragment(db, login_as):
    admin = f.user(db, "admin")
    r = login_as(admin).post(
        "/api/v1/users", json={"email": "otra@example.com", "nombre": "Otra Persona", "rol_global": "usuario"}
    )
    link = r.json()["enlace_invitacion"]
    # fragmento (#): el navegador no lo envía, así el token no queda en logs de servidor ni proxy
    assert link.startswith(f"{get_settings().public_url}/invitacion#")


def test_accept_sets_password_then_login_works(db, invited):
    _, user, token = invited
    assert _login().status_code == 401  # sin contraseña aún
    with freeze_time(NOW):
        r = _accept(token)
    assert r.status_code == 204, r.text
    assert _login().status_code == 200
    db.expire_all()
    assert db.scalars(select(UserInvitation)).one().used_at is not None
    inv = db.scalars(select(UserInvitation)).one()
    logs = {(log.entity, log.entity_id, log.event, log.user_id) for log in db.scalars(select(AuditLog))}
    assert ("user_invitation", inv.id, "invitation_accepted", user.id) in logs
    assert ("user", user.id, "password_change", user.id) in logs
    dump = json.dumps([log.diff for log in db.scalars(select(AuditLog))], ensure_ascii=False)
    assert token not in dump and "argon2" not in dump and PASSWORD not in dump


def test_link_is_single_use(db, invited):
    _, _, token = invited
    with freeze_time(NOW):
        assert _accept(token).status_code == 204
        r = _accept(token, "otra-contraseña-distinta-9")
    assert (r.status_code, r.json()["detail"]) == (400, INVALID)
    assert _login().status_code == 200  # la primera contraseña sigue


@pytest.mark.parametrize(
    ("elapsed", "ok"),
    [(timedelta(hours=71, minutes=59), True), (timedelta(hours=72), False), (timedelta(hours=72, minutes=1), False)],
)
def test_link_expires_after_72_hours(db, invited, elapsed, ok):
    _, _, token = invited
    with freeze_time(NOW) as frozen:
        frozen.tick(elapsed)
        r = _accept(token)
    assert r.status_code == (204 if ok else 400)


@pytest.mark.parametrize("token", ["", "inventado", "x" * 43])
def test_unknown_token_is_generic(db, invited, token):
    r = _accept(token)
    assert (r.status_code, r.json()["detail"]) == (400, INVALID)


def test_short_password_is_rejected_and_link_stays_usable(db, invited):
    _, _, token = invited
    with freeze_time(NOW):
        r = _accept(token, "corta-11ch")
        assert r.status_code == 422
        assert "12 caracteres" in r.json()["detail"]
        assert _accept(token).status_code == 204


def test_reissued_link_invalidates_the_previous(db, invited):
    admin, user, first = invited
    with freeze_time(NOW):
        second, _ = svc.reissue_invitation(db, admin, user)
        assert _accept(first).status_code == 400
        assert _accept(second).status_code == 204


def test_deactivated_user_cannot_accept(db, invited):
    admin, user, token = invited
    svc.deactivate(db, admin, user)
    with freeze_time(NOW):
        assert _accept(token).status_code == 400

"""Cambiar mi contraseña (reglas-negocio §8): verifica la actual con el mismo cerrojo y conteo que el login,
conserva la sesión actual, revoca las demás y lo audita sin contraseñas ni hashes."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, LoginAttempt, User
from app.security import hash_password, verify_password

OLD = "contraseña-actual-123"
NEW = "contraseña-nueva-456"
URL = "/api/v1/auth/contrasena"


@pytest.fixture
def person(db):
    u = User(email="ana@example.com", full_name="Ana Ficticia", global_role="usuario", password_hash=hash_password(OLD))
    db.add(u)
    db.commit()
    return u


def _change(client: TestClient, actual: str = OLD, nueva: str = NEW):
    return client.post(URL, json={"actual": actual, "nueva": nueva})


def _login(password: str):
    return TestClient(app).post("/api/v1/auth/login", json={"email": "ana@example.com", "password": password})


def _me(client: TestClient) -> int:
    return client.get("/api/v1/auth/me").status_code


def test_change_keeps_this_session_and_revokes_the_others(db, person, login_as):
    here, other = login_as(person), login_as(person)
    assert _change(here).status_code == 204
    assert _me(here) == 200  # la sesión desde la que se cambió sigue
    assert _me(other) == 401  # otro dispositivo: debe entrar de nuevo
    db.expire_all()
    assert verify_password(NEW, db.get(User, person.id).password_hash)
    assert _login(NEW).status_code == 200
    assert _login(OLD).status_code == 401


def test_audit_without_passwords_or_hashes(db, person, login_as):
    _change(login_as(person))
    rows = list(db.scalars(select(AuditLog).where(AuditLog.entity_id == person.id, AuditLog.entity == "user")))
    events = {r.event: r.diff for r in rows}
    assert events["password_change"] == {"origen": "propio"}
    assert events["sessions_revoked"] == {"sesiones": 0, "motivo": "cambio_contrasena_propio"}
    dumped = json.dumps([r.diff for r in db.scalars(select(AuditLog))], ensure_ascii=False)
    hashed = db.get(User, person.id).password_hash
    assert OLD not in dumped and NEW not in dumped and hashed not in dumped


def test_wrong_current_password_is_rejected_and_counted(db, person, login_as):
    client = login_as(person)
    r = _change(client, actual="no-es-la-actual-000")
    assert r.status_code == 422
    assert r.json()["detail"] == "La contraseña actual no es correcta"
    db.expire_all()
    assert verify_password(OLD, db.get(User, person.id).password_hash)
    assert [a.outcome for a in db.scalars(select(LoginAttempt))] == ["fallido"]
    (failed,) = db.scalars(select(AuditLog).where(AuditLog.event == "login_failed"))
    assert failed.diff == {"motivo": "contrasena_actual"} and failed.user_id == person.id
    assert _me(client) == 200  # equivocarse no cierra la sesión


def test_five_wrong_current_passwords_lock_like_the_login(db, person, login_as):
    client = login_as(person)
    for _ in range(5):
        assert _change(client, actual="no-es-la-actual-000").status_code == 422
    assert _change(client).status_code == 429  # ni siquiera con la correcta: igual que el login
    db.expire_all()
    assert verify_password(OLD, db.get(User, person.id).password_hash)


@pytest.mark.parametrize(
    ("nueva", "detail"),
    [
        ("corta-123", "La contraseña debe tener al menos 12 caracteres"),
        ("x" * 1025, "La contraseña no puede superar 1024 caracteres"),
        (OLD, "La nueva contraseña debe ser distinta de la actual"),
    ],
)
def test_invalid_new_password(db, person, login_as, nueva, detail):
    r = _change(login_as(person), nueva=nueva)
    assert r.status_code == 422
    assert r.json()["detail"] == detail
    db.expire_all()
    assert verify_password(OLD, db.get(User, person.id).password_hash)


def test_requires_a_session(db, person):
    assert _change(TestClient(app)).status_code == 401


# ---------- mismo contador que el login (reglas-negocio §8) ----------


def test_failed_logins_then_failed_changes_reach_the_lock(db, person, login_as):
    client = login_as(person)
    for _ in range(3):
        assert _login("no-es-la-actual-000").status_code == 401
    for _ in range(2):
        assert _change(client, actual="no-es-la-actual-000").status_code == 422
    assert _change(client).status_code == 429
    assert _login(OLD).status_code == 429  # y el login también: es el mismo contador


def test_failed_changes_then_failed_logins_reach_the_lock(db, person, login_as):
    client = login_as(person)
    for _ in range(3):
        assert _change(client, actual="no-es-la-actual-000").status_code == 422
    for _ in range(2):
        assert _login("no-es-la-actual-000").status_code == 401
    assert _login(OLD).status_code == 429
    assert _change(client).status_code == 429


def test_a_successful_change_resets_the_counter_like_a_login(db, person, login_as):
    client = login_as(person)
    for _ in range(4):
        assert _change(client, actual="no-es-la-actual-000").status_code == 422
    assert _change(client).status_code == 204
    for _ in range(4):
        assert _login("no-es-la-actual-000").status_code == 401  # no 429: el cambio correcto reinició el conteo
    assert _login(NEW).status_code == 200


# ---------- carrera: el usuario o la sesión dejan de valer antes del cerrojo ----------


def _service_change(db, person, session_id: str):
    from app.services import auth as auth_service

    auth_service.change_own_password(
        db, user_id=person.id, email=person.email, session_id=session_id, current=OLD, new=NEW, ip="10.0.0.9"
    )


def test_deactivated_meanwhile_does_not_change_anything(db, person):
    from app.config import utcnow
    from app.services import auth as auth_service
    from app.services.sessions import start_session

    session = start_session(db, person, utcnow())
    person.active = False  # users.deactivate confirmó entre current_user y el cerrojo
    db.commit()
    with pytest.raises(auth_service.SessionGone):
        _service_change(db, person, session.id)
    db.expire_all()
    assert verify_password(OLD, db.get(User, person.id).password_hash)
    assert not list(db.scalars(select(AuditLog).where(AuditLog.event == "password_change")))


def test_session_revoked_meanwhile_does_not_change_anything(db, person):
    from app.config import utcnow
    from app.services import auth as auth_service
    from app.services.sessions import start_session

    session = start_session(db, person, utcnow())
    session.revoked_at = utcnow()  # otro dispositivo cambió la contraseña o la sesión se cerró
    db.commit()
    with pytest.raises(auth_service.SessionGone):
        _service_change(db, person, session.id)
    db.expire_all()
    assert verify_password(OLD, db.get(User, person.id).password_hash)

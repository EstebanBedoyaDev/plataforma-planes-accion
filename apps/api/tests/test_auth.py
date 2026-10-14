"""Autenticación: login con cookie JWT, /me, logout, bloqueo por intentos y auditoría."""

import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from freezegun import freeze_time
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import AuditLog, Base, Department, LoginAttempt, User, UserDepartment
from app.security import create_token, hash_password

PASSWORD = "contraseña-segura-123"
GENERIC = "Correo o contraseña incorrectos"
COOKIE = get_settings().cookie_name
NOW = "2026-10-11 14:00:00"  # UTC


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(engine, expire_on_commit=False)

    def _get_db():
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = _get_db
    with session_factory() as s:
        yield s
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def user(db):
    sso = Department(code="SSO", name="Seguridad y Salud Ocupacional")
    u = User(email="ana@planta.test", full_name="Ana López", password_hash=hash_password(PASSWORD))
    db.add_all([sso, u])
    db.flush()
    db.add(UserDepartment(user_id=u.id, department_id=sso.id, role="coordinador"))
    db.commit()
    return u


def _client(ip: str = "10.0.0.1") -> TestClient:
    return TestClient(app, client=(ip, 50000))


def _login(client: TestClient, email: str = "ana@planta.test", password: str = PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _audit(db, event: str) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.event == event)))


# ---------- login ----------


@freeze_time(NOW)
def test_login_ok_sets_httponly_cookie_and_me_works(db, user):
    c = _client()
    r = _login(c, email="  ANA@planta.test ")  # el email se normaliza
    assert r.status_code == 200, r.text
    set_cookie = r.headers["set-cookie"]
    assert set_cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Secure" not in set_cookie  # desarrollo: http en la red local
    assert f"Max-Age={8 * 3600}" in set_cookie

    me = c.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json() == {
        "id": user.id,
        "nombre": "Ana López",
        "email": "ana@planta.test",
        "rol_global": "usuario",
        "departamentos": [{"id": 1, "codigo": "SSO", "nombre": "Seguridad y Salud Ocupacional", "rol": "coordinador"}],
    }
    assert r.json() == me.json()

    [log] = _audit(db, "login")
    assert (log.entity, log.entity_id, log.user_id) == ("user", user.id, user.id)
    attempt = db.scalars(select(LoginAttempt)).one()
    assert log.diff == {"intento": attempt.id}  # email e IP solo en login_attempts (purga a 90 días)


def test_token_expires_after_configured_hours(db, user):
    with freeze_time(NOW) as frozen:
        c = _client()
        assert _login(c).status_code == 200
        frozen.tick(timedelta(hours=8) - timedelta(seconds=1))
        assert c.get("/api/v1/auth/me").status_code == 200
        frozen.tick(timedelta(seconds=2))
        assert c.get("/api/v1/auth/me").status_code == 401


def test_wrong_password_is_generic(db, user):
    r = _login(_client(), password="otra-contraseña-xx")
    assert r.status_code == 401
    assert r.json() == {"detail": GENERIC}
    assert "set-cookie" not in r.headers

    [log] = _audit(db, "login_failed")
    assert log.entity == "login_attempt"
    assert log.user_id == user.id
    assert log.diff == {"motivo": "credenciales"}
    attempt = db.get(LoginAttempt, log.entity_id)
    assert (attempt.email, attempt.ip, attempt.outcome) == ("ana@planta.test", "10.0.0.1", "fallido")


def test_unknown_email_same_response_as_wrong_password(db, user):
    wrong = _login(_client(), password="otra-contraseña-xx")
    unknown = _login(_client(), email="nadie@planta.test")
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()
    logs = _audit(db, "login_failed")
    assert logs[-1].user_id is None


def test_inactive_user_cannot_login(db, user):
    user.active = False
    db.commit()
    r = _login(_client())
    assert r.status_code == 401
    assert r.json() == {"detail": GENERIC}
    [log] = _audit(db, "login_failed")
    assert log.diff["motivo"] == "inactivo"


def test_user_without_password_cannot_login(db, user):
    user.password_hash = None  # pendiente de invitación
    db.commit()
    assert _login(_client()).status_code == 401


def test_session_of_deactivated_user_is_rejected(db, user):
    c = _client()
    assert _login(c).status_code == 200
    user.active = False
    db.commit()
    assert c.get("/api/v1/auth/me").status_code == 401


def test_login_rejects_malformed_body(db, user):
    r = _client().post("/api/v1/auth/login", json={"email": "ana@planta.test"})
    assert r.status_code == 422


# ---------- bloqueo por intentos ----------


def test_lockout_after_max_failed_attempts(db, user):
    with freeze_time(NOW) as frozen:
        c = _client()
        for _ in range(5):
            assert _login(c, password="mala-contraseña-1").status_code == 401
        # 6.º intento: bloqueado aunque la contraseña sea correcta, sin cookie
        r = _login(c)
        assert r.status_code == 429
        assert "Demasiados intentos" in r.json()["detail"]
        assert "set-cookie" not in r.headers
        assert len(_audit(db, "login_blocked")) == 1

        # otra IP con el mismo email no está bloqueada
        assert _login(_client("10.0.0.2")).status_code == 200

        # los intentos bloqueados no alargan la ventana: 15 min tras el 1.er fallo se libera
        frozen.tick(timedelta(minutes=10))
        assert _login(c).status_code == 429
        frozen.tick(timedelta(minutes=5, seconds=1))
        assert _login(c).status_code == 200


def test_four_failures_do_not_lock(db, user):
    c = _client()
    for _ in range(4):
        assert _login(c, password="mala-contraseña-1").status_code == 401
    assert _login(c).status_code == 200


def test_lock_window_boundary_is_exclusive(db, user):
    """Un fallo cuenta mientras `at` > ahora - 15 min: a los 15:00 exactos del primer fallo ya no cuenta."""
    with freeze_time(NOW) as frozen:
        c = _client()
        _login(c, password="mala-contraseña-1")
        frozen.tick(timedelta(minutes=1))
        for _ in range(4):
            _login(c, password="mala-contraseña-1")
        frozen.tick(timedelta(minutes=13, seconds=59))  # 14:59 tras el primero: 5 fallos en ventana
        assert _login(c).status_code == 429
        frozen.tick(timedelta(seconds=1))  # 15:00 exactos: el primero sale, quedan 4
        assert _login(c).status_code == 200


def test_lockout_also_applies_to_unknown_email(db, user):
    c = _client()
    for _ in range(5):
        assert _login(c, email="nadie@planta.test").status_code == 401
    assert _login(c, email="nadie@planta.test").status_code == 429


def test_successful_login_resets_failure_count(db, user):
    with freeze_time(NOW):
        c = _client()
        for _ in range(4):
            _login(c, password="mala-contraseña-1")
        assert _login(c).status_code == 200
        for _ in range(4):
            assert _login(c, password="mala-contraseña-1").status_code == 401
        assert _login(c).status_code == 200


def test_attempts_are_stored_in_utc(db, user):
    with freeze_time(NOW):
        _login(_client(), password="mala-contraseña-1")
    attempt = db.scalars(select(LoginAttempt)).one()
    assert attempt.at == datetime(2026, 10, 11, 14, 0, 0, tzinfo=UTC).replace(tzinfo=None)  # UTC naive, como utcnow()
    assert (attempt.email, attempt.ip, attempt.outcome) == ("ana@planta.test", "10.0.0.1", "fallido")


def test_audit_never_contains_passwords(db, user):
    c = _client()
    _login(c, password="mala-contraseña-1")
    _login(c)
    c.post("/api/v1/auth/logout")
    db.expire_all()
    dump = json.dumps([log.diff for log in db.scalars(select(AuditLog))], ensure_ascii=False)
    assert PASSWORD not in dump
    assert "mala-contraseña-1" not in dump
    assert "argon2" not in dump


# ---------- /me y logout ----------


def test_me_without_session_is_401(db):
    r = _client().get("/api/v1/auth/me")
    assert r.status_code == 401
    assert r.json() == {"detail": "Sesión no válida o expirada"}


def test_me_with_tampered_token_is_401(db, user):
    c = _client()
    forged = jwt.encode({"sub": str(user.id)}, "otra-clave-que-no-es-la-del-servidor-1234567890", algorithm="HS256")
    c.cookies.set(COOKIE, forged)
    assert c.get("/api/v1/auth/me").status_code == 401


def test_me_with_token_for_missing_user_is_401(db, user):
    c = _client()
    c.cookies.set(COOKIE, create_token(9999))
    assert c.get("/api/v1/auth/me").status_code == 401


def test_logout_clears_cookie(db, user):
    c = _client()
    assert _login(c).status_code == 200
    # Limitación aceptada: el logout borra la cookie pero no revoca el JWT en el servidor
    # (ver docs/reglas-negocio.md §8); la invalidación del lado servidor llega con el cambio de contraseña.
    r = c.post("/api/v1/auth/logout")
    assert r.status_code == 204
    set_cookie = r.headers["set-cookie"]
    assert set_cookie.startswith(f'{COOKIE}=""') or set_cookie.startswith(f"{COOKIE}=;")
    assert "Max-Age=0" in set_cookie
    assert c.get("/api/v1/auth/me").status_code == 401
    [log] = _audit(db, "logout")
    assert (log.entity, log.entity_id, log.user_id) == ("user", user.id, user.id)


def test_logout_without_session_is_ok(db):
    assert _client().post("/api/v1/auth/logout").status_code == 204
    assert _audit(db, "logout") == []


def test_cookie_is_secure_in_production(db, user, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://u:p@db:3306/planes")
    get_settings.cache_clear()
    try:
        r = _login(_client())
        assert r.status_code == 200
        assert "Secure" in r.headers["set-cookie"]
    finally:
        get_settings.cache_clear()

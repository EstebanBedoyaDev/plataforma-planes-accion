"""Autenticación: login con cookie JWT, /me, logout, bloqueo por intentos y auditoría."""

import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from freezegun import freeze_time
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.main import app
from app.models import AuditLog, Department, LoginAttempt, User, UserDepartment, UserSession
from app.security import create_token, hash_password
from app.services import auth as auth_service
from app.services import users as users_service

PASSWORD = "contraseña-segura-123"
GENERIC = "Correo o contraseña incorrectos"
COOKIE = get_settings().cookie_name
NOW = "2026-10-11 14:00:00"  # UTC


def _utc(*args: int) -> datetime:
    """DateTime de BD: UTC sin tzinfo, como utcnow()."""
    return datetime(*args, tzinfo=UTC).replace(tzinfo=None)


FAR_FUTURE = _utc(2099, 1, 1)


@pytest.fixture
def user(db):
    sso = Department(code="SSO", name="Seguridad y Salud Ocupacional")
    u = User(email="ana@planta.test", full_name="Ana López", password_hash=hash_password(PASSWORD))
    db.add_all([sso, u])
    db.flush()
    db.add(UserDepartment(user_id=u.id, department_id=sso.id, role="jefe"))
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
        "departamentos": [{"id": 1, "codigo": "SSO", "nombre": "Seguridad y Salud Ocupacional", "rol": "jefe"}],
        "permisos": {
            "ver_planes": True,
            "gestionar_planes": False,
            "gestionar_departamentos": False,
            "gestionar_usuarios": False,
            "roles_globales_asignables": [],
            "roles_departamento_asignables": [],
            "ver_tablero_areas": True,
            "ver_tablero_infraestructura": False,
            "ver_contratistas": False,
            "gestionar_contratistas": False,
            "temas_revision": [],
            "ver_contratos": False,
            "gestionar_revisores": False,
            "ver_estado_correos": False,
            "exportar_contratistas": False,
            "revisa_contratistas_inicio": False,
        },
        "funciones": {"evidencias": False},
    }
    assert r.json() == me.json()

    [log] = _audit(db, "login")
    assert (log.entity, log.entity_id, log.user_id) == ("user", user.id, user.id)
    attempt = db.scalars(select(LoginAttempt)).one()
    session = db.scalars(select(UserSession)).one()
    assert log.diff == {"intento": attempt.id, "sesion": session.id}  # email e IP solo en login_attempts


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
    token = _session_cookie(c)
    c.post("/api/v1/auth/logout")
    db.expire_all()
    dump = json.dumps([log.diff for log in db.scalars(select(AuditLog))], ensure_ascii=False)
    assert token not in dump
    assert token.split(".")[2] not in dump  # ni siquiera la firma del JWT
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
    c.cookies.set(COOKIE, create_token(9999, "00000000-0000-0000-0000-000000000000", FAR_FUTURE))
    assert c.get("/api/v1/auth/me").status_code == 401


def test_logout_clears_cookie(db, user):
    c = _client()
    assert _login(c).status_code == 200
    r = c.post("/api/v1/auth/logout")
    assert r.status_code == 204
    set_cookie = r.headers["set-cookie"]
    assert set_cookie.startswith(f'{COOKIE}=""') or set_cookie.startswith(f"{COOKIE}=;")
    assert "Max-Age=0" in set_cookie
    assert c.get("/api/v1/auth/me").status_code == 401
    [log] = _audit(db, "logout")
    assert (log.entity, log.entity_id, log.user_id) == ("user", user.id, user.id)
    session = db.scalars(select(UserSession)).one()
    assert log.diff == {"sesion": session.id}


def test_logout_without_session_is_ok(db):
    assert _client().post("/api/v1/auth/logout").status_code == 204
    assert _audit(db, "logout") == []


def test_cookie_is_secure_in_production(db, user, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://u:p@db:3306/planes")
    monkeypatch.setenv("PUBLIC_URL", "https://planes.example.com")
    monkeypatch.setenv("STORAGE_DIR", "/srv/planes/storage")
    for var, value in {"SMTP_HOST": "localhost", "SMTP_PORT": "25", "SMTP_SECURITY": "none"}.items():
        monkeypatch.setenv(var, value)
    monkeypatch.setenv("MAIL_FROM", "avisos@example.com")
    get_settings.cache_clear()
    try:
        r = _login(_client())
        assert r.status_code == 200
        assert "Secure" in r.headers["set-cookie"]
    finally:
        get_settings.cache_clear()


# ---------- sesiones revocables en el servidor ----------


def _session_cookie(c: TestClient) -> str:
    return c.cookies[COOKIE]


def _with_cookie(token: str, ip: str = "10.0.0.1") -> TestClient:
    c = _client(ip)
    c.cookies.set(COOKIE, token)
    return c


@freeze_time(NOW)
def test_login_creates_server_session_with_jti(db, user):
    c = _client()
    assert _login(c).status_code == 200
    session = db.scalars(select(UserSession)).one()
    payload = jwt.decode(_session_cookie(c), options={"verify_signature": False})
    assert payload["jti"] == session.id
    assert session.user_id == user.id
    assert session.created_at == _utc(2026, 10, 11, 14, 0)
    assert session.expires_at == _utc(2026, 10, 11, 22, 0)  # + SESSION_HOURS
    assert session.revoked_at is None
    [log] = _audit(db, "login")
    assert log.diff["sesion"] == session.id


def test_user_sessions_has_no_ip_or_user_agent(db):
    assert set(UserSession.__table__.columns.keys()) == {"id", "user_id", "created_at", "expires_at", "revoked_at"}


def test_copied_token_is_rejected_after_logout(db, user):
    c = _client()
    assert _login(c).status_code == 200
    stolen = _session_cookie(c)
    assert c.post("/api/v1/auth/logout").status_code == 204
    assert _with_cookie(stolen).get("/api/v1/auth/me").status_code == 401
    db.expire_all()
    assert db.scalars(select(UserSession)).one().revoked_at is not None


def test_logout_revokes_only_that_session(db, user):
    pc, phone = _client(), _client("10.0.0.7")
    assert _login(pc).status_code == 200
    assert _login(phone).status_code == 200
    assert pc.post("/api/v1/auth/logout").status_code == 204
    assert pc.get("/api/v1/auth/me").status_code == 401
    assert phone.get("/api/v1/auth/me").status_code == 200


def test_logout_with_revoked_session_does_not_audit_twice(db, user):
    c = _client()
    assert _login(c).status_code == 200
    stolen = _session_cookie(c)
    c.post("/api/v1/auth/logout")
    assert _with_cookie(stolen).post("/api/v1/auth/logout").status_code == 204
    assert len(_audit(db, "logout")) == 1


def test_expired_server_session_is_rejected_even_if_jwt_is_valid(db, user):
    c = _client()
    assert _login(c).status_code == 200
    session = db.scalars(select(UserSession)).one()
    session.expires_at = _utc(2000, 1, 1)
    db.commit()
    assert c.get("/api/v1/auth/me").status_code == 401


def test_token_with_unknown_jti_is_rejected(db, user):
    c = _with_cookie(create_token(user.id, "11111111-1111-1111-1111-111111111111", FAR_FUTURE))
    assert c.get("/api/v1/auth/me").status_code == 401


def test_token_without_jti_is_rejected(db, user):
    exp = datetime.now(tz=UTC) + timedelta(hours=1)
    legacy = jwt.encode({"sub": str(user.id), "iat": datetime.now(tz=UTC), "exp": exp}, get_settings().jwt_key)
    assert _with_cookie(legacy).get("/api/v1/auth/me").status_code == 401


def test_token_with_session_of_another_user_is_rejected(db, user):
    other = User(email="beto@planta.test", full_name="Beto", password_hash=hash_password(PASSWORD))
    db.add(other)
    db.commit()
    c = _client()
    assert _login(c).status_code == 200
    session = db.scalars(select(UserSession)).one()
    forged = create_token(other.id, session.id, session.expires_at)  # firma válida, sub cambiado
    assert _with_cookie(forged).get("/api/v1/auth/me").status_code == 401


def test_set_password_revokes_all_sessions(db, user):
    pc, phone = _client(), _client("10.0.0.7")
    assert _login(pc).status_code == 200
    assert _login(phone).status_code == 200
    auth_service.set_password(db, user, "otra-contraseña-segura-456", actor_id=user.id)
    assert pc.get("/api/v1/auth/me").status_code == 401
    assert phone.get("/api/v1/auth/me").status_code == 401
    assert _login(_client(), password=PASSWORD).status_code == 401
    assert _login(_client(), password="otra-contraseña-segura-456").status_code == 200

    [revoked] = _audit(db, "sessions_revoked")
    assert (revoked.entity, revoked.entity_id, revoked.user_id) == ("user", user.id, user.id)
    assert revoked.diff == {"sesiones": 2, "motivo": "cambio_contrasena"}
    [changed] = _audit(db, "password_change")
    dump = json.dumps(changed.diff, ensure_ascii=False) if changed.diff else ""
    assert "argon2" not in dump and "otra-contraseña" not in dump


def test_deactivate_user_revokes_all_sessions(db, user):
    admin = User(email="admin@planta.test", full_name="Admin", global_role="admin")
    db.add(admin)
    db.commit()
    c = _client()
    assert _login(c).status_code == 200
    token = _session_cookie(c)
    users_service.deactivate(db, admin, user)
    # aunque alguien reactivara al usuario, la sesión antigua sigue revocada
    user.active = True
    db.commit()
    assert _with_cookie(token).get("/api/v1/auth/me").status_code == 401
    [log] = _audit(db, "deactivate")
    assert log.diff == {"active": [True, False]}
    assert log.user_id == admin.id
    [revoked] = _audit(db, "sessions_revoked")
    assert revoked.diff == {"sesiones": 1, "motivo": "desactivacion"}


def test_revoke_all_ignores_already_revoked_or_expired(db, user):
    with freeze_time(NOW) as frozen:
        a, b = _client(), _client("10.0.0.7")
        assert _login(a).status_code == 200
        a.post("/api/v1/auth/logout")
        assert _login(b).status_code == 200
        frozen.tick(timedelta(hours=9))  # la sesión de b ya venció
        c = _client("10.0.0.8")
        assert _login(c).status_code == 200
        auth_service.set_password(db, user, "otra-contraseña-segura-456", actor_id=user.id)
        [revoked] = _audit(db, "sessions_revoked")
        assert revoked.diff["sesiones"] == 1


# ---------- límite por IP (sin importar el correo) ----------


def _fail_many(c: TestClient, n: int, prefix: str = "u") -> list[int]:
    return [_login(c, email=f"{prefix}{i}@planta.test", password="mala-contraseña-1").status_code for i in range(n)]


def test_ip_is_blocked_after_30_failures_with_different_emails(db, user):
    with freeze_time(NOW) as frozen:
        c = _client("10.0.0.66")
        assert set(_fail_many(c, 30)) == {401}
        r = _login(c)  # credenciales correctas, correo nunca usado desde esta IP
        assert r.status_code == 429
        assert r.json()["detail"] == "Demasiados intentos fallidos. Intenta de nuevo más tarde."
        assert "set-cookie" not in r.headers
        [log] = _audit(db, "login_blocked")
        assert log.diff == {"motivo": "bloqueado_ip"}

        assert _login(_client("10.0.0.67")).status_code == 200  # otra IP no se afecta

        frozen.tick(timedelta(minutes=15))
        assert _login(c).status_code == 200


def test_29_failures_from_one_ip_do_not_block(db, user):
    c = _client("10.0.0.66")
    assert set(_fail_many(c, 29)) == {401}
    assert _login(c).status_code == 200


def test_successful_login_does_not_reset_ip_limit(db, user):
    c = _client("10.0.0.66")
    _fail_many(c, 20, prefix="a")
    assert _login(c).status_code == 200
    _fail_many(c, 10, prefix="b")
    assert _login(c).status_code == 429


def test_ip_limit_is_configurable(db, user, monkeypatch):
    monkeypatch.setenv("LOGIN_MAX_ATTEMPTS_PER_IP", "3")
    get_settings.cache_clear()
    try:
        c = _client("10.0.0.66")
        assert set(_fail_many(c, 3)) == {401}
        assert _login(c).status_code == 429
    finally:
        get_settings.cache_clear()


def test_trusted_network_is_exempt_from_ip_limit_but_not_from_email_limit(db, user, monkeypatch):
    monkeypatch.setenv("LOGIN_TRUSTED_NETWORKS", "192.168.10.0/24, 10.50.0.0/16")
    get_settings.cache_clear()
    try:
        plant = _client("192.168.10.20")
        assert set(_fail_many(plant, 35)) == {401}
        assert _login(plant).status_code == 200  # la planta (NAT) no queda bloqueada

        for _ in range(5):
            assert _login(plant, password="mala-contraseña-1").status_code == 401
        assert _login(plant).status_code == 429  # el tope por correo+IP se mantiene

        outside = _client("10.0.0.66")
        assert set(_fail_many(outside, 30)) == {401}
        assert _login(outside).status_code == 429
    finally:
        get_settings.cache_clear()


def test_login_uses_forwarded_ip_only_from_trusted_proxy(db, user, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXIES", "10.9.0.1/32")
    get_settings.cache_clear()
    try:
        via_proxy = _client("10.9.0.1")
        via_proxy.headers["X-Forwarded-For"] = "203.0.113.5"
        via_proxy.post("/api/v1/auth/login", json={"email": "ana@planta.test", "password": "mala-contraseña-1"})
        direct = _client("10.0.0.3")
        direct.headers["X-Forwarded-For"] = "203.0.113.99"  # falsificado: no viene de un proxy de confianza
        direct.post("/api/v1/auth/login", json={"email": "ana@planta.test", "password": "mala-contraseña-1"})
        db.expire_all()
        assert [a.ip for a in db.scalars(select(LoginAttempt).order_by(LoginAttempt.id))] == [
            "203.0.113.5",
            "10.0.0.3",
        ]
    finally:
        get_settings.cache_clear()


# ---------- cerrojo del login ----------


def test_lock_wait_timeout_is_429_and_recorded(db, user, monkeypatch):
    def _timeout(*args, **kwargs):
        raise OperationalError("INSERT INTO login_locks", {}, Exception(1205, "Lock wait timeout exceeded"))

    monkeypatch.setattr(auth_service, "_lock_statement", _timeout)
    r = _login(_client())
    assert r.status_code == 429
    assert r.json()["detail"] == "Demasiados intentos fallidos. Intenta de nuevo más tarde."
    [log] = _audit(db, "login_blocked")
    assert log.diff == {"motivo": "espera_cerrojo"}
    assert log.user_id == user.id
    attempt = db.get(LoginAttempt, log.entity_id)
    assert (attempt.email, attempt.outcome) == ("ana@planta.test", "bloqueado")


def test_other_database_errors_are_not_hidden_as_429(db, user, monkeypatch):
    def _broken(*args, **kwargs):
        raise OperationalError("INSERT INTO login_locks", {}, Exception(2013, "Lost connection"))

    monkeypatch.setattr(auth_service, "_lock_statement", _broken)
    with pytest.raises(OperationalError):
        auth_service.authenticate(db, "ana@planta.test", PASSWORD, "10.0.0.1")


def test_authenticate_rejects_open_transaction(db, user):
    db.scalar(select(User.id))  # abre transacción: la lectura sería anterior al cerrojo
    with pytest.raises(RuntimeError, match="transacción abierta"):
        auth_service.authenticate(db, "ana@planta.test", PASSWORD, "10.0.0.1")


def test_lock_rows_do_not_store_readable_ip(db, user):
    from app.models import LoginLock

    _login(_client("10.0.0.66"))
    [lock] = db.scalars(select(LoginLock)).all()
    assert "10.0.0.66" not in lock.key
    assert len(lock.key) == 64

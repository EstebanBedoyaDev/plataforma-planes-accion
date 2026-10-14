"""Bloqueo atómico: intentos simultáneos desde la misma IP no superan el tope de fallos (MySQL real)."""

import threading
from collections import Counter

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import AuditLog, LoginAttempt, LoginLock, User, UserSession
from app.security import hash_password
from app.services import auth as auth_service

pytestmark = pytest.mark.mysql

THREADS = 20
IP = "10.77.0.1"
PASSWORD = "contraseña-segura-123"


@pytest.fixture
def session_factory(engine, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    factory = sessionmaker(engine, expire_on_commit=False)

    def _clean():
        with factory() as s:
            for model in (AuditLog, UserSession, LoginAttempt, LoginLock, User):
                s.execute(delete(model))
            s.commit()

    _clean()

    def _get_db():
        with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _get_db
    yield factory
    app.dependency_overrides.clear()
    _clean()


@pytest.fixture
def settings_env(monkeypatch):
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


def _add_user(factory, email: str = "ana@planta.test") -> int:
    with factory() as s:
        u = User(email=email, full_name="Ana", password_hash=hash_password(PASSWORD))
        s.add(u)
        s.commit()
        return u.id


def _parallel_logins(email: str | None, password: str, ip: str = IP) -> Counter:
    """20 logins a la vez desde `ip`. email None = un correo distinto por hilo."""
    barrier = threading.Barrier(THREADS)
    codes: list[int] = []
    lock = threading.Lock()

    def worker(i: int) -> None:
        with TestClient(app, client=(ip, 40000 + i)) as c:
            barrier.wait()
            r = c.post("/api/v1/auth/login", json={"email": email or f"u{i}@planta.test", "password": password})
        with lock:
            codes.append(r.status_code)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert len(codes) == THREADS
    return Counter(codes)


def test_parallel_failed_logins_never_exceed_limit(session_factory):
    _add_user(session_factory)

    codes = _parallel_logins("ana@planta.test", "mala-contraseña-1")

    assert set(codes) <= {401, 429}
    assert codes[401] <= 5
    assert codes[401] + codes[429] == THREADS
    with session_factory() as s:
        failed = s.scalar(select(func.count()).where(LoginAttempt.outcome == "fallido"))
        blocked = s.scalar(select(func.count()).where(LoginAttempt.outcome == "bloqueado"))
    assert failed == codes[401] <= 5
    assert blocked == codes[429]


def test_parallel_failures_with_different_emails_never_exceed_ip_limit(session_factory, settings_env):
    settings_env.setenv("LOGIN_MAX_ATTEMPTS_PER_IP", "5")
    codes = _parallel_logins(None, "mala-contraseña-1")
    assert codes[401] <= 5
    assert codes[401] + codes[429] == THREADS


def test_trusted_network_still_enforces_email_limit_in_parallel(session_factory, settings_env):
    settings_env.setenv("LOGIN_TRUSTED_NETWORKS", "10.77.0.0/16")
    _add_user(session_factory)
    codes = _parallel_logins("ana@planta.test", "mala-contraseña-1")
    assert codes[401] <= 5
    assert codes[401] + codes[429] == THREADS


def test_password_change_during_login_does_not_leave_live_session(session_factory, monkeypatch):
    """Un login que verificó la clave vieja no crea sesión si el cambio de clave se confirma mientras tanto."""
    user_id = _add_user(session_factory)
    verified = threading.Event()
    changed = threading.Event()
    real_verify = auth_service.verify_password

    def slow_verify(password, password_hash):
        ok = real_verify(password, password_hash)
        verified.set()
        changed.wait(timeout=10)
        return ok

    monkeypatch.setattr(auth_service, "verify_password", slow_verify)
    result: dict = {}

    def login():
        with TestClient(app, client=(IP, 40000)) as c:
            result["r"] = c.post("/api/v1/auth/login", json={"email": "ana@planta.test", "password": PASSWORD})

    t = threading.Thread(target=login)
    t.start()
    assert verified.wait(timeout=10)
    monkeypatch.setattr(auth_service, "verify_password", real_verify)
    with session_factory() as s:
        auth_service.set_password(s, s.get(User, user_id), "otra-contraseña-segura-456", actor_id=user_id)
    changed.set()
    t.join(timeout=30)

    assert result["r"].status_code == 401
    with session_factory() as s:
        live = s.scalar(select(func.count()).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None)))
    assert live == 0

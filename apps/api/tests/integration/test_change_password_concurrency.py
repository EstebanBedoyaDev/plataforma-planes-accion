"""«Cambiar mi contraseña» en MySQL real (reglas-negocio §8): el rollback inicial y el cerrojo de login_locks en
REPEATABLE READ, y que intentos simultáneos con la actual incorrecta no superan el tope (mismo contador del login)."""

import threading
from collections import Counter

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker

from app.config import get_settings, utcnow
from app.db import get_db
from app.main import app
from app.models import AuditLog, LoginAttempt, LoginLock, User, UserSession
from app.security import create_token, hash_password, verify_password
from app.services import auth as auth_service
from app.services.sessions import start_session

pytestmark = pytest.mark.mysql

THREADS = 20
OLD = "contraseña-actual-123"
NEW = "contraseña-nueva-456"


@pytest.fixture
def factory(engine, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    f = sessionmaker(engine, expire_on_commit=False)

    def _clean():
        with f() as s:
            for model in (AuditLog, UserSession, LoginAttempt, LoginLock, User):
                s.execute(delete(model))
            s.commit()

    _clean()

    def _get_db():
        with f() as s:
            yield s

    app.dependency_overrides[get_db] = _get_db
    get_settings.cache_clear()
    yield f
    app.dependency_overrides.clear()
    _clean()


def _user_with_sessions(f, n: int) -> tuple[int, str, list[str]]:
    with f() as s:
        u = User(email="ana@planta.test", full_name="Ana", password_hash=hash_password(OLD))
        s.add(u)
        s.flush()
        sessions = [start_session(s, u, utcnow()) for _ in range(n)]
        s.commit()
        return u.id, u.email, [x.id for x in sessions]


def test_change_after_a_read_keeps_this_session_and_revokes_the_others(factory):
    user_id, email, (keep, other) = _user_with_sessions(factory, 2)
    with factory() as s:
        s.get(User, user_id)  # como current_user: la petición ya leyó antes de llegar al servicio
        assert s.in_transaction()
        auth_service.change_own_password(
            s, user_id=user_id, email=email, session_id=keep, current=OLD, new=NEW, ip="10.88.0.1"
        )
    with factory() as s:
        assert verify_password(NEW, s.get(User, user_id).password_hash)
        assert s.get(UserSession, keep).revoked_at is None
        assert s.get(UserSession, other).revoked_at is not None


def test_parallel_wrong_current_passwords_do_not_exceed_the_limit(factory):
    user_id, _, (session_id,) = _user_with_sessions(factory, 1)
    with factory() as s:
        expires = s.get(UserSession, session_id).expires_at
    cookie = {get_settings().cookie_name: create_token(user_id, session_id, expires)}
    barrier = threading.Barrier(THREADS)
    codes: list[int] = []
    lock = threading.Lock()

    def worker(i: int) -> None:
        with TestClient(app, client=("10.88.0.2", 41000 + i), cookies=cookie) as c:
            barrier.wait()
            r = c.post("/api/v1/auth/contrasena", json={"actual": "no-es-la-actual-000", "nueva": NEW})
        with lock:
            codes.append(r.status_code)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    limit = get_settings().login_max_attempts
    assert Counter(codes) == {422: limit, 429: THREADS - limit}
    with factory() as s:
        failed = s.scalar(select(func.count()).where(LoginAttempt.outcome == "fallido"))
        assert failed == limit
        assert verify_password(OLD, s.get(User, user_id).password_hash)

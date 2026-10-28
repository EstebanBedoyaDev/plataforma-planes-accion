"""Configuración común de pytest.

SECRET_KEY es obligatoria siempre (app.config). Se fija aquí, antes de importar la app, una clave de prueba
explícita que tiene prioridad sobre la de `apps/api/.env`.

`db`: SQLite en memoria (StaticPool) compartida con la app vía `dependency_overrides[get_db]`.
"""

import os

os.environ["SECRET_KEY"] = "clave-de-prueba-solo-para-tests-0123456789abcdef"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.config import get_settings, utcnow  # noqa: E402
from app.db import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, User  # noqa: E402
from app.security import create_token  # noqa: E402
from app.services.sessions import start_session  # noqa: E402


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
def login_as(db):
    """Cliente con sesión de `user` creada directamente (sin pasar por argon2 en cada test)."""

    def _login_as(user: User) -> TestClient:
        session = start_session(db, user, utcnow())
        db.commit()
        client = TestClient(app)
        client.cookies.set(get_settings().cookie_name, create_token(user.id, session.id, session.expires_at))
        return client

    return _login_as

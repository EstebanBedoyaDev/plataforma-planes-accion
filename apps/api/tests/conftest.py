"""Configuración común de pytest.

SECRET_KEY es obligatoria siempre (app.config). Se fija aquí, antes de importar la app, una clave de prueba
explícita que tiene prioridad sobre la de `apps/api/.env`.

`db`: SQLite en memoria (StaticPool) compartida con la app vía `dependency_overrides[get_db]`.
`fixed_today(d)`: fija el "hoy en la planta" que reciben los routers (`dependency_overrides[plant_today_dep]`).
`storage_dir` (autouse): el almacenamiento de archivos apunta a `tmp_path`; ningún test escribe en el real.
`smtp` (autouse): smtplib.SMTP/SMTP_SSL sustituidos por un falso (tests/fake_smtp.py); ningún test envía correo.
"""

import os

os.environ["SECRET_KEY"] = "clave-de-prueba-solo-para-tests-0123456789abcdef"

import smtplib  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import storage  # noqa: E402
from app.config import get_settings, utcnow  # noqa: E402
from app.db import get_db  # noqa: E402
from app.deps import plant_today_dep  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, User  # noqa: E402
from app.security import create_token  # noqa: E402
from app.services.sessions import start_session  # noqa: E402
from tests.fake_smtp import Outbox, make_fake  # noqa: E402


@pytest.fixture(autouse=True)
def storage_dir(tmp_path, monkeypatch):
    path = tmp_path / "storage"
    monkeypatch.setattr(storage, "configured_dir", lambda: path)
    return path


@pytest.fixture(autouse=True)
def smtp(monkeypatch):
    outbox = Outbox()
    monkeypatch.setattr(smtplib, "SMTP", make_fake(outbox, ssl=False))
    monkeypatch.setattr(smtplib, "SMTP_SSL", make_fake(outbox, ssl=True))
    return outbox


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


@pytest.fixture
def fixed_today(db):
    """Fija `plant_today_dep` para la app; `db` limpia los overrides al terminar."""

    def _fix(d):
        app.dependency_overrides[plant_today_dep] = lambda: d

    return _fix


@pytest.fixture
def evidences_on(monkeypatch):
    """Flujo anterior (reglas-negocio §2.4): evidencias encendidas (`EVIDENCIAS_HABILITADAS=true`). Por defecto están
    apagadas (decisión del cliente, 2026-11-28) y el aprobador marca la acción como cumplida."""
    monkeypatch.setattr(get_settings(), "evidencias_habilitadas", True)


@pytest.fixture
def evidences_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "evidencias_habilitadas", False)

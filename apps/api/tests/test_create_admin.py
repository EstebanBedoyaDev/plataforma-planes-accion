"""make create-admin: pide datos por consola, valida y crea el administrador con registro en audit_log."""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cli import create_admin
from app.models import AuditLog, Base, User
from app.security import verify_password

GOOD = "una-contraseña-larga"


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


def _feed(monkeypatch, inputs: list[str], passwords: list[str]):
    inputs_it, passwords_it = iter(inputs), iter(passwords)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs_it))
    monkeypatch.setattr(create_admin, "getpass", lambda _prompt="": next(passwords_it))


def test_creates_admin_with_audit(monkeypatch, capsys, session_factory):
    _feed(monkeypatch, [" Admin@Planta.test ", "Administración Planta"], [GOOD, GOOD])
    assert create_admin.main(session_factory) == 0

    with session_factory() as db:
        u = db.scalars(select(User)).one()
        assert (u.email, u.full_name, u.global_role, u.active) == (
            "admin@planta.test",
            "Administración Planta",
            "admin",
            True,
        )
        assert verify_password(GOOD, u.password_hash)
        [log] = db.scalars(select(AuditLog)).all()
        assert (log.entity, log.entity_id, log.event, log.user_id) == ("user", u.id, "create", None)
        assert "password" not in str(log.diff) and GOOD not in str(log.diff)
    out = capsys.readouterr()
    assert GOOD not in out.out + out.err


def test_rejects_short_password_then_accepts(monkeypatch, capsys, session_factory):
    _feed(monkeypatch, ["admin@planta.test", "Admin"], ["corta", GOOD, GOOD])
    assert create_admin.main(session_factory) == 0
    assert "al menos 12 caracteres" in capsys.readouterr().out


def test_rejects_mismatched_confirmation(monkeypatch, capsys, session_factory):
    _feed(monkeypatch, ["admin@planta.test", "Admin"], [GOOD, GOOD + "x", GOOD, GOOD])
    assert create_admin.main(session_factory) == 0
    assert "no coinciden" in capsys.readouterr().out


def test_rejects_invalid_email_then_accepts(monkeypatch, capsys, session_factory):
    _feed(monkeypatch, ["no-es-un-correo", "admin@planta.test", "Admin"], [GOOD, GOOD])
    assert create_admin.main(session_factory) == 0
    assert "Correo no válido" in capsys.readouterr().out


def test_fails_if_email_exists(monkeypatch, capsys, session_factory):
    with session_factory() as db:
        db.add(User(email="admin@planta.test", full_name="Ya existe"))
        db.commit()
    _feed(monkeypatch, ["admin@planta.test", "Admin"], [GOOD, GOOD])
    assert create_admin.main(session_factory) == 1
    assert "Ya existe un usuario" in capsys.readouterr().err
    with session_factory() as db:
        assert len(db.scalars(select(User)).all()) == 1


def test_concurrent_duplicate_is_reported_cleanly(monkeypatch, capsys, session_factory):
    """Si otro proceso crea el mismo correo entre la comprobación y el INSERT, mensaje claro y sin traza."""
    from app.services import auth as auth_service

    real_scalar = auth_service.Session.scalar
    calls = {"n": 0}

    def scalar_then_race(self, stmt, *a, **kw):
        calls["n"] += 1
        if calls["n"] == 1:  # la comprobación previa no ve al otro proceso…
            with session_factory() as other:
                other.add(User(email="admin@planta.test", full_name="Otro proceso"))
                other.commit()
            return None
        return real_scalar(self, stmt, *a, **kw)

    monkeypatch.setattr(auth_service.Session, "scalar", scalar_then_race)
    _feed(monkeypatch, ["admin@planta.test", "Admin"], [GOOD, GOOD])
    assert create_admin.main(session_factory) == 1
    assert "Ya existe un usuario" in capsys.readouterr().err

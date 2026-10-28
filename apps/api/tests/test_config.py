import logging
from datetime import UTC, date, datetime

import pytest
from freezegun import freeze_time
from pydantic import ValidationError

from app.config import (
    DEV_DATABASE_URL,
    DEV_PUBLIC_URL,
    Settings,
    deployment_warnings,
    get_settings,
    plant_today,
    utcnow,
)

ENV_VARS = (
    "ENV",
    "DATABASE_URL",
    "PUBLIC_URL",
    "PLANT_TZ",
    "SECRET_KEY",
    "SESSION_HOURS",
    "LOGIN_MAX_ATTEMPTS_PER_IP",
    "LOGIN_TRUSTED_NETWORKS",
    "TRUSTED_PROXIES",
)
KEY = "k" * 40


@pytest.fixture
def clean_env(monkeypatch):
    """Aísla los tests del entorno y del .env local. Deja una SECRET_KEY válida (obligatoria siempre)."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for var in ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("SECRET_KEY", KEY)
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


def _settings(**kwargs) -> Settings:
    return Settings(_env_file=None, **kwargs)


def test_development_defaults(clean_env):
    s = _settings()
    assert s.env == "development"
    assert s.database_url == DEV_DATABASE_URL
    assert s.public_url == DEV_PUBLIC_URL
    assert s.plant_tz == "America/Guatemala"
    assert s.session_hours == 8
    assert (s.login_max_attempts, s.login_window_minutes) == (5, 15)


@pytest.mark.parametrize("env", ["development", "production"])
def test_secret_key_required_in_every_env(clean_env, env):
    clean_env.setenv("ENV", env)
    clean_env.setenv("DATABASE_URL", "mysql+pymysql://u:p@db:3306/x")
    clean_env.delenv("SECRET_KEY")
    with pytest.raises(ValidationError, match="SECRET_KEY.*secrets.token_urlsafe"):
        _settings()


@pytest.mark.parametrize("value", ["", "   ", "corta"])
def test_secret_key_rejects_empty_or_short(clean_env, value):
    clean_env.setenv("SECRET_KEY", value)
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        _settings()


def test_reads_environment_variables(clean_env):
    clean_env.setenv("DATABASE_URL", "mysql+pymysql://u:p@db:3306/x")
    clean_env.setenv("PLANT_TZ", "America/Bogota")
    clean_env.setenv("SECRET_KEY", "s" * 40)
    clean_env.setenv("SESSION_HOURS", "4")
    s = _settings()
    assert s.database_url == "mysql+pymysql://u:p@db:3306/x"
    assert s.plant_tz == "America/Bogota"
    assert s.secret_key.get_secret_value() == "s" * 40
    assert s.session_hours == 4


def test_invalid_plant_tz_fails(clean_env):
    clean_env.setenv("PLANT_TZ", "America/NoExiste")
    with pytest.raises(ValidationError, match="PLANT_TZ"):
        _settings()


def test_production_requires_database_url(clean_env):
    clean_env.setenv("ENV", "production")
    clean_env.setenv("SECRET_KEY", "s" * 40)
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        _settings()


def test_production_rejects_dev_database_url(clean_env):
    clean_env.setenv("ENV", "production")
    clean_env.setenv("SECRET_KEY", "s" * 40)
    clean_env.setenv("DATABASE_URL", DEV_DATABASE_URL)
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        _settings()


def test_production_ok_with_all_values(clean_env):
    clean_env.setenv("ENV", "production")
    clean_env.setenv("DATABASE_URL", "mysql+pymysql://u:p@db:3306/x")
    clean_env.setenv("PUBLIC_URL", "https://planes.example.com/")
    clean_env.setenv("SECRET_KEY", "s" * 40)
    s = _settings()
    assert s.env == "production"
    assert s.public_url == "https://planes.example.com"  # sin barra final: base de los enlaces


@pytest.mark.parametrize("value", [None, DEV_PUBLIC_URL])
def test_production_requires_public_url(clean_env, value):
    clean_env.setenv("ENV", "production")
    clean_env.setenv("DATABASE_URL", "mysql+pymysql://u:p@db:3306/x")
    if value:
        clean_env.setenv("PUBLIC_URL", value)
    with pytest.raises(ValidationError, match="PUBLIC_URL"):
        _settings()


@freeze_time("2026-10-12 03:00:00")  # UTC: ya es 12; en Guatemala (UTC-6) aún es 11
def test_plant_today_uses_plant_timezone(clean_env):
    clean_env.setenv("PLANT_TZ", "America/Guatemala")  # no depender del .env local
    assert plant_today() == date(2026, 10, 11)


@freeze_time("2026-10-12 03:00:00")
def test_plant_today_respects_configured_tz(clean_env):
    clean_env.setenv("PLANT_TZ", "Asia/Jakarta")  # UTC+7 → 12 de octubre
    assert plant_today() == date(2026, 10, 12)


@freeze_time("2026-10-12 03:00:00")
def test_utcnow_is_naive_utc(clean_env):
    clean_env.setenv("PLANT_TZ", "Asia/Jakarta")  # la zona de la planta no afecta a las marcas de tiempo
    assert utcnow() == datetime(2026, 10, 12, 3, 0, 0, tzinfo=UTC).replace(tzinfo=None)
    assert utcnow().tzinfo is None  # columnas DATETIME de MySQL: sin zona, por convención UTC


def test_login_network_defaults(clean_env):
    s = _settings()
    assert s.login_max_attempts_per_ip == 30
    assert s.login_trusted_networks == []
    assert s.trusted_proxies == []


def test_networks_are_read_as_comma_separated_cidrs(clean_env):
    clean_env.setenv("LOGIN_TRUSTED_NETWORKS", "192.168.10.0/24, 10.50.0.0/16")
    clean_env.setenv("TRUSTED_PROXIES", "10.9.0.1")
    s = _settings()
    assert [str(n) for n in s.login_trusted_networks] == ["192.168.10.0/24", "10.50.0.0/16"]
    assert [str(n) for n in s.trusted_proxies] == ["10.9.0.1/32"]


@pytest.mark.parametrize("value", ["192.168.10.1/24", "no-es-red", "300.0.0.0/8"])
def test_invalid_network_fails(clean_env, value):
    clean_env.setenv("LOGIN_TRUSTED_NETWORKS", value)
    with pytest.raises(ValidationError, match="LOGIN_TRUSTED_NETWORKS|login_trusted_networks"):
        _settings()


def test_production_without_trusted_proxies_starts_with_warning(clean_env, caplog):
    clean_env.setenv("ENV", "production")
    clean_env.setenv("DATABASE_URL", "mysql+pymysql://u:p@db:3306/x")
    clean_env.setenv("PUBLIC_URL", "https://planes.example.com")
    s = _settings()  # arranca igual
    assert any("TRUSTED_PROXIES" in w for w in deployment_warnings(s))
    clean_env.setenv("TRUSTED_PROXIES", "10.9.0.1")
    assert deployment_warnings(_settings()) == []


def test_development_has_no_deployment_warnings(clean_env):
    assert deployment_warnings(_settings()) == []


def test_startup_logs_deployment_warnings(clean_env, caplog):
    clean_env.setenv("ENV", "production")
    clean_env.setenv("DATABASE_URL", "mysql+pymysql://u:p@db:3306/x")
    clean_env.setenv("PUBLIC_URL", "https://planes.example.com")
    from app.main import log_deployment_warnings

    with caplog.at_level(logging.WARNING, logger="app"):
        log_deployment_warnings()
    assert any("TRUSTED_PROXIES" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)

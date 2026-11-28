"""Configuración del despliegue (infra/): la API solo cree el X-Forwarded-For que llega desde Caddy.

Se lee el texto de infra/.env.prod.example y de infra/docker-compose.prod.yml (sin dependencias nuevas) para que la
IP fija de Caddy y TRUSTED_PROXIES no se separen, y se comprueba con ese valor que el bloqueo de login ve la IP real
del cliente y no la del proxy.
"""

import re
from ipaddress import ip_address, ip_network
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.client_ip import resolve_client_ip
from app.config import get_settings
from app.main import app
from app.models import LoginAttempt, User
from app.security import hash_password

INFRA = Path(__file__).resolve().parents[3] / "infra"
ENV_EXAMPLE = INFRA / ".env.prod.example"
COMPOSE = INFRA / "docker-compose.prod.yml"
CLIENT = "198.51.100.23"  # IP pública de documentación (RFC 5737), ficticia


def _env_value(name: str) -> str:
    match = re.search(rf"^{name}=(.*)$", ENV_EXAMPLE.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"{name} no está en {ENV_EXAMPLE.name}"
    return match.group(1).strip().strip('"')


def _trusted() -> list:
    return [ip_network(n.strip()) for n in _env_value("TRUSTED_PROXIES").split(",") if n.strip()]


def _compose() -> str:
    return COMPOSE.read_text(encoding="utf-8")


def _caddy_ip() -> str:
    match = re.search(r"caddy:.*?ipv4_address:\s*([\d.]+)", _compose(), re.DOTALL)
    assert match, "Caddy necesita una IP fija en la red edge"
    return match.group(1)


def _edge_subnet():
    match = re.search(r"edge:.*?subnet:\s*([\d./]+)", _compose(), re.DOTALL)
    assert match, "la red edge necesita una subred fija"
    return ip_network(match.group(1))


def test_trusted_proxies_is_only_caddy():
    trusted = _trusted()
    caddy = ip_address(_caddy_ip())
    assert caddy in _edge_subnet()
    assert trusted and any(caddy in n for n in trusted)
    # Solo Caddy: nada más amplio que una IP (ni la subred de la api ni la de mysql)
    assert all(n.num_addresses == 1 for n in trusted)


def test_mysql_is_not_published_and_only_caddy_publishes_ports():
    services = re.split(r"\n  (?=[a-z_]+:\n)", _compose().split("\nservices:\n", 1)[1].split("\nnetworks:\n", 1)[0])
    with_ports = [s.split(":", 1)[0].strip() for s in services if re.search(r"^\s+ports:", s, re.MULTILINE)]
    assert with_ports == ["caddy"]


@pytest.mark.parametrize(
    ("peer", "forwarded", "expected"),
    [
        ("caddy", CLIENT, CLIENT),  # Caddy pone la IP real de la conexión
        ("caddy", None, "caddy"),  # sin cabecera: la del proxy (no debería pasar)
        ("172.31.250.20", "203.0.113.9", "172.31.250.20"),  # otro contenedor de la red: no es Caddy, no se le cree
        ("10.0.0.7", "203.0.113.9", "10.0.0.7"),  # conexión directa con XFF falsificado
    ],
)
def test_client_ip_with_production_trusted_proxies(peer, forwarded, expected):
    caddy = _caddy_ip()
    peer = caddy if peer == "caddy" else peer
    expected = caddy if expected == "caddy" else expected
    assert resolve_client_ip(peer, forwarded, _trusted()) == expected


def test_login_lock_sees_client_ip_behind_caddy(db, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXIES", _env_value("TRUSTED_PROXIES"))
    get_settings.cache_clear()
    try:
        db.add(User(email="ana@planta.test", full_name="Ana López", password_hash=hash_password("clave-larga-123")))
        db.commit()
        via_caddy = TestClient(app, client=(_caddy_ip(), 50000))
        via_caddy.headers["X-Forwarded-For"] = CLIENT
        via_caddy.post("/api/v1/auth/login", json={"email": "ana@planta.test", "password": "mala-contraseña-1"})
        db.expire_all()
        assert [a.ip for a in db.scalars(select(LoginAttempt))] == [CLIENT]
    finally:
        get_settings.cache_clear()


# ---------- topes del cuerpo: Caddy nunca rechaza lo que la API acepta ----------

CADDYFILE = INFRA / "caddy" / "Caddyfile"
UNITS = {"KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "KB": 1000, "MB": 1000**2, "GB": 1000**3}


def _bytes(size: str) -> int:
    match = re.fullmatch(r"(\d+)([KMG]i?B)", size.strip())
    assert match, f"tamaño de Caddy no reconocido: {size}"
    return int(match.group(1)) * UNITS[match.group(2)]


def _caddy_limits() -> tuple[str, str]:
    """(tope de subidas por defecto, tope del resto de /api) del Caddyfile."""
    text = CADDYFILE.read_text(encoding="utf-8")
    upload = re.search(r"max_size \{\$BODY_MAX_SIZE:([^}]+)\}", text)
    rest = re.search(r"handle /api/\* \{.*?max_size (\S+)", text, re.DOTALL)
    assert upload and rest
    return upload.group(1), rest.group(1)


def test_caddy_body_limits_cover_the_api_limits():
    from app.main import MAX_BODY, MULTIPART_EXTRA
    from app.routers.imports import MAX_REQUEST

    default_upload, rest = _caddy_limits()
    configured_upload = _env_value("BODY_MAX_SIZE")
    evidence = int(_env_value("EVIDENCE_MAX_MB")) * 1024 * 1024 + MULTIPART_EXTRA
    for upload in (default_upload, configured_upload):
        assert _bytes(upload) >= evidence, "una evidencia del tamaño máximo no pasaría Caddy"
        assert _bytes(upload) >= MAX_REQUEST, "un Excel del tamaño máximo no pasaría Caddy"
    assert _bytes(rest) >= MAX_BODY

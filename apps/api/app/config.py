"""Configuración leída de variables de entorno y de `apps/api/.env`.

La fecha de 'hoy' se calcula SIEMPRE en la zona horaria de la planta. Las marcas de tiempo (DateTime) se guardan
en UTC; PLANT_TZ solo sirve para calcular 'hoy' y para mostrar.
"""

import ipaddress
from datetime import UTC, date, datetime, time
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, IPvAnyNetwork, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = API_DIR / ".env"
# Solo para desarrollo (ignorada por git). En producción STORAGE_DIR es obligatoria y absoluta.
DEV_STORAGE_DIR = API_DIR / "storage"

# Solo para desarrollo: coincide con infra/docker-compose.yml. En producción DATABASE_URL es obligatorio.
DEV_DATABASE_URL = "mysql+pymysql://planes:planes_dev@localhost:3306/planes?charset=utf8mb4"
DEV_PUBLIC_URL = "http://localhost:5173"  # Vite (make web); en producción PUBLIC_URL es obligatorio
DEV_MAIL_FROM = "Agroaceite en Acción <avisos@example.com>"
# Con ENV=production estos valores de correo deben venir explícitos (variables o .env), no por defecto.
PRODUCTION_SMTP_FIELDS = ("smtp_host", "smtp_port", "smtp_security", "mail_from")
MIN_SECRET_KEY_LEN = 32
SECRET_KEY_HELP = 'genera una con: python -c "import secrets; print(secrets.token_urlsafe(48))"'

# Lista de redes CIDR en una variable de entorno: "192.168.10.0/24, 10.50.0.0/16" (vacía = ninguna).
Networks = Annotated[list[IPvAnyNetwork], NoDecode]


class Settings(BaseSettings):
    # hide_input_in_errors: DATABASE_URL lleva contraseña; no debe salir en el error de arranque.
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    env: Literal["development", "production"] = "development"
    database_url: str = DEV_DATABASE_URL
    # URL del frontend: base de los enlaces de invitación.
    public_url: str = DEV_PUBLIC_URL
    # Por confirmar con el cliente (país de la planta). Guatemala = America/Guatemala (UTC-6).
    plant_tz: str = "America/Guatemala"
    # Obligatoria en TODOS los entornos (ENV vale "development" por defecto: nunca una clave fija de respaldo).
    secret_key: SecretStr | None = None

    # Sesión y login
    session_hours: int = Field(8, ge=1, le=24 * 30)
    cookie_name: str = "planes_session"
    login_max_attempts: int = Field(5, ge=1)
    login_window_minutes: int = Field(15, ge=1)
    # Fallos desde una IP en la ventana, sin importar el correo (evita probar una clave contra muchos correos).
    login_max_attempts_per_ip: int = Field(30, ge=1)
    # Redes de la planta (NAT): no aplica el tope por IP, sí el de correo+IP. Requisito del despliegue.
    login_trusted_networks: Networks = []
    # Proxies inversos de los que se acepta X-Forwarded-For. Vacío = se usa la IP de la conexión TCP.
    trusted_proxies: Networks = []

    # Archivos subidos (evidencias y originales del importador): nombre en disco = UUID (reglas-negocio §2.4).
    storage_dir: Path | None = None
    evidence_max_mb: int = Field(10, ge=1, le=100)
    evidence_max_pending: int = Field(10, ge=1, le=100)  # evidencias pendientes por acción
    # Evidencias apagadas por defecto (decisión del cliente, 2026-11-28): el aprobador marca la acción como cumplida.
    # Con true vuelve el flujo anterior (subir evidencia -> en revisión -> aprobar). Nada se borra al apagarlas.
    evidencias_habilitadas: bool = False
    # Contratistas (reglas-negocio §11.7): código de país que se antepone a un teléfono local de 8 dígitos en el
    # enlace de WhatsApp (wa.me). Guatemala por defecto.
    contractor_phone_country_code: str = Field("502", pattern=r"^[1-9][0-9]{0,3}$")

    # Correo (reglas-negocio §5). Por defecto, Mailpit de infra/docker-compose.yml. Gmail en producción:
    # smtp.gmail.com, 465 + ssl (o 587 + starttls), la cuenta como usuario y una contraseña de aplicación.
    smtp_host: str = "localhost"
    smtp_port: int = Field(1025, ge=1, le=65535)
    smtp_security: Literal["none", "starttls", "ssl"] = "none"
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_timeout_seconds: int = Field(30, ge=1, le=300)
    mail_from: str = DEV_MAIL_FROM
    # Job de avisos: hora de la planta desde la que genera los del día; tope de correos por día; intentos.
    alerts_time: time = time(6, 30)
    alerts_daily_cap: int = Field(400, ge=1, le=10_000)
    alerts_max_attempts: int = Field(3, ge=1, le=20)

    @field_validator("login_trusted_networks", "trusted_proxies", mode="before")
    @classmethod
    def _split_networks(cls, v: object) -> object:
        if isinstance(v, str):
            return [part.strip() for part in v.split(",") if part.strip()]
        return v

    @field_validator("storage_dir", "smtp_username", "smtp_password", mode="before")
    @classmethod
    def _empty_is_none(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("smtp_host")
    @classmethod
    def _clean_host(cls, v: str) -> str:
        v = v.strip()
        if not v or any(c.isspace() for c in v):
            raise ValueError("SMTP_HOST no válido")
        return v

    @field_validator("mail_from")
    @classmethod
    def _valid_from(cls, v: str) -> str:
        v = v.strip()
        if "@" not in v or "\r" in v or "\n" in v:
            raise ValueError("MAIL_FROM no válido (p. ej. Agroaceite en Acción <avisos@example.com>)")
        return v

    @field_validator("public_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.strip().rstrip("/")

    @field_validator("plant_tz")
    @classmethod
    def _valid_tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"PLANT_TZ inválida: {v!r} (usa un nombre IANA, p. ej. America/Guatemala)") from e
        return v

    @model_validator(mode="after")
    def _required_secrets(self) -> "Settings":
        key = self.secret_key.get_secret_value().strip() if self.secret_key else ""
        if len(key) < MIN_SECRET_KEY_LEN:
            raise ValueError(
                f"SECRET_KEY es obligatoria en todos los entornos y debe tener al menos {MIN_SECRET_KEY_LEN} "
                f"caracteres; {SECRET_KEY_HELP} y ponla en apps/api/.env"
            )
        if self.env == "production" and self.database_url == DEV_DATABASE_URL:
            raise ValueError("ENV=production requiere definir DATABASE_URL (ver apps/api/.env.example)")
        if self.env == "production" and self.public_url == DEV_PUBLIC_URL:
            raise ValueError("ENV=production requiere definir PUBLIC_URL (ver apps/api/.env.example)")
        if self.env == "production" and self.storage_dir is None:
            raise ValueError("ENV=production requiere definir STORAGE_DIR (ver apps/api/.env.example)")
        if self.env == "production" and not self.storage_dir.is_absolute():
            raise ValueError("STORAGE_DIR debe ser una ruta absoluta en producción")
        if self.env == "production":
            self._check_production_mail()
        return self

    def _check_production_mail(self) -> None:
        if missing := [f.upper() for f in PRODUCTION_SMTP_FIELDS if f not in self.model_fields_set]:
            raise ValueError(f"ENV=production requiere definir {', '.join(missing)} (ver apps/api/.env.example)")
        local = is_local_host(self.smtp_host)
        if self.smtp_security == "none" and not local:
            raise ValueError("SMTP_SECURITY=none solo se permite con un servidor SMTP local; usa starttls o ssl")
        if not local and (not self.smtp_username or self.smtp_password is None):
            raise ValueError("ENV=production requiere SMTP_USERNAME y SMTP_PASSWORD con un servidor SMTP externo")

    @property
    def jwt_key(self) -> str:
        assert self.secret_key is not None  # garantizado por _required_secrets
        return self.secret_key.get_secret_value()

    @property
    def storage_path(self) -> Path:
        return self.storage_dir or DEV_STORAGE_DIR

    @property
    def evidence_max_bytes(self) -> int:
        return self.evidence_max_mb * 1024 * 1024

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.plant_tz)


def is_local_host(host: str) -> bool:
    """Servidor SMTP en esta máquina (Mailpit en desarrollo): localhost, 127.0.0.0/8 o ::1."""
    host = host.strip().strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def deployment_warnings(s: Settings) -> list[str]:
    """Configuración que no impide arrancar pero es insegura o problemática en producción."""
    warnings = []
    if s.env == "production" and not s.trusted_proxies:
        warnings.append(
            "TRUSTED_PROXIES está vacío en producción: la IP del login es la de la conexión TCP. Detrás de un "
            "proxy inverso todos los usuarios comparten la IP del proxy y el bloqueo por IP los bloquea juntos. "
            "Configura TRUSTED_PROXIES y LOGIN_TRUSTED_NETWORKS (docs/reglas-negocio.md §8)."
        )
    return warnings


@lru_cache
def get_settings() -> Settings:
    return Settings()


def evidences_enabled() -> bool:
    """`EVIDENCIAS_HABILITADAS` (reglas-negocio §2.4). Se lee en cada petición (los tests la cambian)."""
    return get_settings().evidencias_habilitadas


def plant_today() -> date:
    return datetime.now(tz=get_settings().tz).date()


def plant_end_of_day_utc(d: date) -> datetime:
    """Instante (UTC, con zona) en que termina el día `d` en la planta: 23:59:59 hora de la planta. Meta de la cuenta
    regresiva (reglas-negocio §4.1): el navegador solo resta instantes, nunca usa su zona horaria."""
    local = datetime.combine(d, time(23, 59, 59), tzinfo=get_settings().tz)
    return local.astimezone(UTC)


def plant_date(utc: datetime) -> date:
    """Fecha en la zona de la planta de una marca de tiempo UTC sin tzinfo (solo para mostrar)."""
    return utc.replace(tzinfo=UTC).astimezone(get_settings().tz).date()


def utcnow() -> datetime:
    """Marca de tiempo para columnas DateTime: UTC sin tzinfo. Nunca usar datetime.now() sin zona."""
    return datetime.now(tz=UTC).replace(tzinfo=None)

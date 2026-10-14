"""Configuración leída de variables de entorno y de `apps/api/.env`.

La fecha de 'hoy' se calcula SIEMPRE en la zona horaria de la planta. Las marcas de tiempo (DateTime) se guardan
en UTC; PLANT_TZ solo sirve para calcular 'hoy' y para mostrar.
"""

from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

# Solo para desarrollo: coincide con infra/docker-compose.yml. En producción DATABASE_URL es obligatorio.
DEV_DATABASE_URL = "mysql+pymysql://planes:planes_dev@localhost:3306/planes?charset=utf8mb4"
MIN_SECRET_KEY_LEN = 32
SECRET_KEY_HELP = 'genera una con: python -c "import secrets; print(secrets.token_urlsafe(48))"'


class Settings(BaseSettings):
    # hide_input_in_errors: DATABASE_URL lleva contraseña; no debe salir en el error de arranque.
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    env: Literal["development", "production"] = "development"
    database_url: str = DEV_DATABASE_URL
    # Por confirmar con el cliente (país de la planta). Guatemala = America/Guatemala (UTC-6).
    plant_tz: str = "America/Guatemala"
    # Obligatoria en TODOS los entornos (ENV vale "development" por defecto: nunca una clave fija de respaldo).
    secret_key: SecretStr | None = None

    # Sesión y login
    session_hours: int = Field(8, ge=1, le=24 * 30)
    cookie_name: str = "planes_session"
    login_max_attempts: int = Field(5, ge=1)
    login_window_minutes: int = Field(15, ge=1)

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
        return self

    @property
    def jwt_key(self) -> str:
        assert self.secret_key is not None  # garantizado por _required_secrets
        return self.secret_key.get_secret_value()

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.plant_tz)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def plant_today() -> date:
    return datetime.now(tz=get_settings().tz).date()


def utcnow() -> datetime:
    """Marca de tiempo para columnas DateTime: UTC sin tzinfo. Nunca usar datetime.now() sin zona."""
    return datetime.now(tz=UTC).replace(tzinfo=None)

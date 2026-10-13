"""Configuración leída de variables de entorno y de `apps/api/.env`.

La fecha de 'hoy' se calcula SIEMPRE en la zona horaria de la planta. Las marcas de tiempo (DateTime) se guardan
en UTC; PLANT_TZ solo sirve para calcular 'hoy' y para mostrar.
"""

from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

# Solo para desarrollo: coincide con infra/docker-compose.yml. En producción DATABASE_URL es obligatorio.
DEV_DATABASE_URL = "mysql+pymysql://planes:planes_dev@localhost:3306/planes?charset=utf8mb4"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    env: Literal["development", "production"] = "development"
    database_url: str = DEV_DATABASE_URL
    # Por confirmar con el cliente (país de la planta). Guatemala = America/Guatemala (UTC-6).
    plant_tz: str = "America/Guatemala"
    secret_key: SecretStr | None = None

    @field_validator("plant_tz")
    @classmethod
    def _valid_tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"PLANT_TZ inválida: {v!r} (usa un nombre IANA, p. ej. America/Guatemala)") from e
        return v

    @model_validator(mode="after")
    def _production_requires_secrets(self) -> "Settings":
        if self.env != "production":
            return self
        missing = []
        if self.database_url == DEV_DATABASE_URL:
            missing.append("DATABASE_URL")
        if self.secret_key is None or not self.secret_key.get_secret_value():
            missing.append("SECRET_KEY")
        if missing:
            raise ValueError(f"ENV=production requiere definir {', '.join(missing)} (ver apps/api/.env.example)")
        return self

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

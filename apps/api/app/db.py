"""Engine y sesión de SQLAlchemy 2.0.

Cada conexión fija `time_zone = '+00:00'`: los DateTime (created_at, audit_log.at…) se guardan en UTC aunque
el servidor MySQL tenga otra zona por defecto.

`hide_parameters=True`: un error de SQLAlchemy (IntegrityError, DataError…) no incluye los valores de la sentencia
en su mensaje, que acaba en los logs de la API y del job de avisos (textos de acciones, correos, hashes).
"""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

UTC_INIT_COMMAND = "SET time_zone = '+00:00'"


def make_engine(url: str) -> Engine:
    connect_args = {"init_command": UTC_INIT_COMMAND} if url.startswith("mysql") else {}
    return create_engine(url, pool_pre_ping=True, pool_recycle=3600, hide_parameters=True, connect_args=connect_args)


engine = make_engine(get_settings().database_url)  # no conecta hasta el primer uso
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dependencia de FastAPI: una sesión por request."""
    with SessionLocal() as session:
        yield session

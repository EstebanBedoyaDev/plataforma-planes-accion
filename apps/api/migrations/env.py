"""Entorno de Alembic. Los modelos (app.models) son la fuente de verdad del esquema."""

from logging.config import fileConfig

from alembic import context

from app.config import get_settings
from app.db import make_engine
from app.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# Prioridad: -x url=... > sqlalchemy.url (los tests la fijan) > DATABASE_URL de la configuración.
DB_URL = context.get_x_argument(as_dictionary=True).get("url") or config.get_main_option("sqlalchemy.url")
DB_URL = DB_URL or get_settings().database_url

COMPARE_OPTS = {"compare_type": True, "compare_server_default": True}


def run_migrations_offline() -> None:
    context.configure(url=DB_URL, target_metadata=target_metadata, literal_binds=True, **COMPARE_OPTS)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = make_engine(DB_URL)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata, **COMPARE_OPTS)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

"""Fixtures comunes de los tests contra MySQL real.

Usan TEST_DATABASE_URL (por defecto la BD `planes_test` de infra/docker-compose.yml), nunca la de desarrollo:
los tests la vacían. Se saltan si no hay MySQL; con REQUIRE_MYSQL=1 (CI) fallan en su lugar.
"""

import os
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import make_url, text
from sqlalchemy.exc import OperationalError

from app.db import make_engine

API_DIR = Path(__file__).resolve().parents[2]
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL", "mysql+pymysql://planes:planes_dev@localhost:3306/planes_test?charset=utf8mb4"
)


@pytest.fixture(scope="module")
def engine():
    # Los tests hacen downgrade base / borran filas: nunca contra una BD que no sea de pruebas.
    db_name = make_url(TEST_DATABASE_URL).database or ""
    if not db_name.endswith("_test"):
        pytest.fail(f"TEST_DATABASE_URL debe apuntar a una BD *_test (apunta a {db_name!r}); el test la vacía")
    eng = make_engine(TEST_DATABASE_URL)
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except OperationalError as e:
        eng.dispose()
        if os.getenv("REQUIRE_MYSQL") == "1":
            pytest.fail(f"REQUIRE_MYSQL=1 pero MySQL no está disponible: {e}")
        pytest.skip("MySQL no disponible (make up y crea planes_test; ver docs/desarrollo.md)")
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def alembic_cfg(engine) -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL.replace("%", "%%"))
    return cfg

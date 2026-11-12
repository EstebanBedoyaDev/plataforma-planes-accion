from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateTable

from app.main import app
from app.models import Base

client = TestClient(app)


def test_health():
    assert client.get("/api/v1/health").json() == {"status": "ok"}


def test_schema_compiles_for_mysql():
    ddl = [str(CreateTable(t).compile(dialect=mysql.dialect())) for t in Base.metadata.sorted_tables]
    joined = "\n".join(ddl)
    assert "CREATE TABLE actions" in joined
    assert "ENUM('pendiente','en_progreso','en_revision','completada','cancelada')" in joined


def test_schema_creates_on_sqlite():
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    assert {"actions", "plans", "evidences", "audit_log", "responsible_aliases"} <= set(Base.metadata.tables)

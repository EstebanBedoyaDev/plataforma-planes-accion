from io import BytesIO
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateTable

from app.main import app
from app.models import Base

client = TestClient(app)
SSO = Path(__file__).parent / "fixtures" / "real" / "SSO.xlsx"


def _synthetic_xlsx() -> bytes:
    """Plantilla mínima sintética (no depende de datos del cliente)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cronograma"
    ws["C3"] = "CRONOGRAMA DE ACTIVIDADES DEPARTAMENTO CALIDAD"
    ws["H4"], ws["J4"] = "FECHA INICIO", "2026-10-01"
    for i, h in enumerate(
        ["#", "Actividades", "Evidencia esperada", "Responsable", "Fecha Inicio", "Fecha Fin", "x", "Status"]
    ):
        ws.cell(13, 2 + i, h)
    ws["B14"] = "DEPARTAMENTO CALIDAD"
    rows = [
        (
            1,
            "Actualizar manual de calidad",
            "Manual v3 aprobado",
            "Ana",
            "2026-10-01",
            "2026-10-05",
            None,
            "En Proceso",
        ),
        (2, "Auditoría interna", "Informe", "Ana", "2026-10-01", "2026-12-15", None, "Completado"),
    ]
    for r, row in enumerate(rows, start=15):
        for i, v in enumerate(row):
            ws.cell(r, 2 + i, v)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_health():
    assert client.get("/api/v1/health").json() == {"status": "ok"}


def test_preview_synthetic():
    r = client.post(
        "/api/v1/imports/preview?as_of=2026-10-11",
        files={"file": ("calidad.xlsx", _synthetic_xlsx())},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["department_name"] == "CALIDAD"
    assert [a["condition"] for a in body["actions"]] == ["vencida", "cumplida"]
    assert body["summary"]["cumplimiento_a_la_fecha"] == 0.0  # 1 exigible, no completada


@pytest.mark.skipif(not SSO.exists(), reason="sin fixtures reales")
def test_preview_real_sso():
    r = client.post("/api/v1/imports/preview?as_of=2026-10-11", files={"file": ("SSO.xlsx", SSO.read_bytes())})
    assert r.status_code == 200
    assert r.json()["summary"]["por_condicion"]["vencida"] == 9


def test_rejects_non_excel():
    r = client.post("/api/v1/imports/preview", files={"file": ("x.csv", b"a,b")})
    assert r.status_code == 415


def test_rejects_corrupt_excel():
    r = client.post("/api/v1/imports/preview", files={"file": ("x.xlsx", b"not a zip")})
    assert r.status_code == 422


def test_schema_compiles_for_mysql():
    ddl = [str(CreateTable(t).compile(dialect=mysql.dialect())) for t in Base.metadata.sorted_tables]
    joined = "\n".join(ddl)
    assert "CREATE TABLE actions" in joined
    assert "ENUM('pendiente','en_progreso','en_revision','completada','cancelada')" in joined


def test_schema_creates_on_sqlite():
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    assert {"actions", "plans", "evidences", "audit_log", "responsible_aliases"} <= set(Base.metadata.tables)

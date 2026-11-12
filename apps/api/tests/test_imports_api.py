"""Importador por API (docs/reglas-negocio.md §9): solo el coordinador de planta importa; "hoy" es el de la planta."""

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests import factories as f
from tests.excel_builders import historic_xlsx

AS_OF = date(2026, 10, 11)
SSO = Path(__file__).parent / "fixtures" / "real" / "SSO.xlsx"
PREVIEW = "/api/v1/imports/preview"


@pytest.fixture
def org(db, fixed_today):
    fixed_today(AS_OF)
    sso = f.dept(db, "SSO")
    return {
        "sso": sso,
        "admin": f.user(db, "admin", {sso: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "inactivo": f.user(db, "coordinador_planta", active=False),
    }


def _preview(client: TestClient, data: bytes | None = None, name: str = "calidad.xlsx", **params):
    return client.post(PREVIEW, params=params, files={"archivo": (name, data or historic_xlsx())})


# ---------- Bloque 0: sesión y permisos ----------


def test_preview_requires_session(db):
    r = _preview(TestClient(app))
    assert r.status_code == 401
    assert r.json()["detail"] == "Sesión no válida o expirada"


@pytest.mark.parametrize("who", ["admin", "gerencia", "jefe", "resp"])
def test_preview_forbidden_without_manage_plans(org, login_as, who):
    assert _preview(login_as(org[who])).status_code == 403


def test_preview_inactive_coordinator_has_no_session(org, login_as):
    assert _preview(login_as(org["inactivo"])).status_code == 401


def test_preview_coordinator_uses_plant_today(org, login_as):
    r = _preview(login_as(org["coord"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["as_of"] == AS_OF.isoformat()
    assert body["department_name"] == "CALIDAD"
    assert [a["condition"] for a in body["actions"]] == ["vencida", "cumplida"]
    assert body["summary"]["cumplimiento_a_la_fecha"] == 0.0  # 1 exigible, no completada


def test_preview_ignores_as_of_and_profile_params(org, login_as):
    """La API no acepta fecha de corte ni perfil forzado: as_of queda solo para el CLI (make import-check)."""
    r = _preview(login_as(org["coord"]), as_of="2030-01-01", profile="hallazgo_accion")
    assert r.status_code == 200
    assert r.json()["as_of"] == AS_OF.isoformat()
    assert r.json()["profile"] == "accion_evidencia"


def test_preview_rejects_non_excel(org, login_as):
    assert _preview(login_as(org["coord"]), b"a,b", name="x.csv").status_code == 415


def test_preview_rejects_corrupt_excel(org, login_as):
    r = _preview(login_as(org["coord"]), b"not a zip")
    assert r.status_code == 422


def test_preview_checks_permission_before_reading_file(org, login_as):
    """Sin permiso, 403 aunque el archivo no sea Excel: no se analiza nada de quien no puede importar."""
    assert _preview(login_as(org["jefe"]), b"a,b", name="x.csv").status_code == 403


@pytest.mark.skipif(not SSO.exists(), reason="sin fixtures reales")
@pytest.mark.filterwarnings("ignore:Data Validation extension")
def test_preview_real_sso(org, login_as):
    r = _preview(login_as(org["coord"]), SSO.read_bytes(), name="SSO.xlsx")
    assert r.status_code == 200
    assert r.json()["summary"]["por_condicion"]["vencida"] == 9

"""API de departamentos: el admin crea, edita y desactiva; el listado se filtra con can_view_department."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.domain.condition import Status
from app.main import app
from app.models import AuditLog, Department
from tests import factories as f


@pytest.fixture
def org(db):
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    closed = f.dept(db, "OLD", active=False)
    return {
        "rh": rh,
        "sso": sso,
        "closed": closed,
        "admin": f.user(db, "admin"),
        "admin_rh": f.user(db, "admin", {rh: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "sin_dpto": f.user(db),
    }


def _codes(r) -> list[str]:
    assert r.status_code == 200, r.text
    return [d["codigo"] for d in r.json()]


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("admin", ["OLD", "RH", "SSO"]),  # gestiona el catálogo: los ve todos, también inactivos
        ("admin_rh", ["OLD", "RH", "SSO"]),
        ("coord", ["RH", "SSO"]),
        ("gerencia", ["RH", "SSO"]),
        ("jefe", ["SSO"]),
        ("resp", ["SSO"]),
        ("sin_dpto", []),
    ],
)
def test_list_by_role(db, org, login_as, who, expected):
    assert _codes(login_as(org[who]).get("/api/v1/departments")) == expected


def test_list_requires_session(db, org):
    assert TestClient(app).get("/api/v1/departments").status_code == 401


def test_admin_creates_department_with_audit(db, org, login_as):
    r = login_as(org["admin"]).post(
        "/api/v1/departments", json={"codigo": " cal ", "nombre": "Calidad", "sede": "Planta Norte"}
    )
    assert r.status_code == 201, r.text
    assert r.json() == {
        "id": r.json()["id"],
        "codigo": "CAL",
        "nombre": "Calidad",
        "sede": "Planta Norte",
        "dias_aviso": 15,  # sin dias_aviso: el umbral por defecto de la API (reglas-negocio §3)
        "activo": True,
        "tipo": "areas",
    }
    log = db.scalars(select(AuditLog).where(AuditLog.entity == "department")).one()
    assert (log.event, log.entity_id, log.user_id) == ("create", r.json()["id"], org["admin"].id)
    assert log.diff["code"] == [None, "CAL"]


def test_admin_creates_department_with_explicit_warn_days(db, org, login_as):
    r = login_as(org["admin"]).post("/api/v1/departments", json={"codigo": "MAN", "nombre": "Mant.", "dias_aviso": 10})
    assert r.status_code == 201, r.text
    assert r.json()["dias_aviso"] == 10


def test_admin_edits_and_deactivates_with_diff(db, org, login_as):
    c = login_as(org["admin"])
    r = c.patch(f"/api/v1/departments/{org['rh'].id}", json={"nombre": "Recursos Humanos", "activo": False})
    assert r.status_code == 200, r.text
    assert (r.json()["nombre"], r.json()["activo"]) == ("Recursos Humanos", False)
    log = db.scalars(select(AuditLog).where(AuditLog.entity == "department", AuditLog.event == "update")).one()
    assert log.diff == {"name": ["Departamento RH", "Recursos Humanos"], "active": [True, False]}
    assert "RH" not in _codes(login_as(org["coord"]).get("/api/v1/departments"))


def test_patch_without_changes_records_nothing(db, org, login_as):
    r = login_as(org["admin"]).patch(f"/api/v1/departments/{org['rh'].id}", json={"nombre": "Departamento RH"})
    assert r.status_code == 200
    assert db.scalars(select(AuditLog).where(AuditLog.entity == "department")).all() == []


def test_duplicate_code_is_409(db, org, login_as):
    c = login_as(org["admin"])
    assert c.post("/api/v1/departments", json={"codigo": "rh", "nombre": "Otro"}).status_code == 409
    assert c.patch(f"/api/v1/departments/{org['sso'].id}", json={"codigo": "RH"}).status_code == 409


@pytest.mark.parametrize("who", ["coord", "gerencia", "jefe", "resp", "sin_dpto"])
def test_only_admin_writes(db, org, login_as, who):
    c = login_as(org[who])
    assert c.post("/api/v1/departments", json={"codigo": "CAL", "nombre": "Calidad"}).status_code == 403
    assert c.patch(f"/api/v1/departments/{org['sso'].id}", json={"nombre": "X"}).status_code == 403
    db.expire_all()
    assert db.scalar(select(Department).where(Department.code == "CAL")) is None


def test_unknown_department_is_404(db, org, login_as):
    assert login_as(org["admin"]).patch("/api/v1/departments/9999", json={"nombre": "X"}).status_code == 404


# ---------- guarda: no se desactiva un departamento con trabajo abierto ----------


@pytest.mark.parametrize("plan_status", ["borrador", "activo"])
def test_cannot_deactivate_with_open_plans(db, org, login_as, plan_status):
    plan = f.plan(db, org["sso"], status=plan_status)
    r = login_as(org["admin"]).patch(f"/api/v1/departments/{org['sso'].id}", json={"activo": False})
    assert r.status_code == 409
    assert "planes" in r.json()["detail"]
    assert r.json()["planes"] == [{"id": plan.id, "titulo": plan.title, "estado": plan_status}]
    db.expire_all()
    assert db.get(Department, org["sso"].id).active is True


def test_cannot_deactivate_with_open_actions(db, org, login_as):
    plan = f.plan(db, org["sso"], status="cerrado")
    a = f.action(db, org["sso"], org["resp"], Status.EN_PROGRESO, plan=plan)  # dato heredado incoherente
    r = login_as(org["admin"]).patch(f"/api/v1/departments/{org['sso'].id}", json={"activo": False})
    assert r.status_code == 409
    assert [x["id"] for x in r.json()["acciones"]] == [a.id]


def test_deactivates_when_all_plans_closed(db, org, login_as):
    plan = f.plan(db, org["sso"], status="cerrado")
    f.action(db, org["sso"], org["resp"], Status.COMPLETADA, plan=plan)
    r = login_as(org["admin"]).patch(f"/api/v1/departments/{org['sso'].id}", json={"activo": False})
    assert r.status_code == 200, r.text

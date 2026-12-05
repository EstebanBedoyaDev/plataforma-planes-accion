"""API de planes y acciones: routers delgados sobre app/services/plans.py y actions.py."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.domain.condition import Status
from app.main import app
from app.models import Action, AuditLog
from tests import factories as f


@pytest.fixture
def org(db):
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    return {
        "rh": rh,
        "sso": sso,
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}, name="Persona Responsable"),
        "resp2": f.user(db, memberships={sso: "responsable"}),
    }


def _new_plan(c: TestClient, org, **kw) -> dict:
    body = {
        "departamento_id": org["sso"].id,
        "titulo": "Plan SSO 2026",
        "fecha_inicio": "2026-10-11",
        "fecha_fin": "2027-01-22",
        **kw,
    }
    r = c.post("/api/v1/plans", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _new_action(c: TestClient, plan_id: int, **kw) -> dict:
    r = c.post(f"/api/v1/plans/{plan_id}/actions", json={"accion": "Actualizar el procedimiento", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_requires_session(db, org):
    c = TestClient(app)
    assert c.get("/api/v1/plans").status_code == 401
    assert c.post("/api/v1/plans", json={}).status_code == 401


def test_coordinator_creates_plan_and_actions(db, org, login_as, fixed_today):
    fixed_today(date(2026, 10, 11))
    c = login_as(org["coord"])
    plan = _new_plan(c, org)
    assert plan == {
        "id": plan["id"],
        "departamento_id": org["sso"].id,
        "titulo": "Plan SSO 2026",
        "fecha_inicio": "2026-10-11",
        "fecha_fin": "2027-01-22",
        "auditoria_id": None,
        "estado": "activo",
        "departamento": {"id": org["sso"].id, "codigo": "SSO", "nombre": "Departamento SSO", "tipo": "areas"},
        "transiciones_disponibles": [{"destino": "cerrado", "motivo_obligatorio": False}],
        "editable": True,
        "acciones_creables": True,
        "responsable_obligatorio": False,
        "reprogramable": True,
        "indicadores": {
            "total": 0,
            "completadas": 0,
            "completadas_a_tiempo": 0,
            "vencidas": 0,
            "por_vencer": 0,
            "en_revision": 0,
            "cumplimiento_a_la_fecha": None,
            "oportunidad": None,
        },
        "hoy_planta": "2026-10-11",
    }
    a = _new_action(
        c,
        plan["id"],
        hallazgo="Falta registro de capacitación",
        evidencia_esperada="Lista de asistencia",
        tipo_hallazgo="nc_menor",
        prioridad="alta",
        responsable_id=org["resp"].id,
        fecha_inicio="2027-01-31",
        plazo_meses=1,
    )
    assert a["seq"] == 1
    assert (a["fecha_limite"], a["fecha_limite_original"]) == ("2027-02-28", "2027-02-28")
    assert a["responsable"] == {"id": org["resp"].id, "nombre": "Persona Responsable"}
    assert (a["estado"], a["avance"]) == ("pendiente", None)
    assert _new_action(c, plan["id"], fecha_limite="2026-12-01")["seq"] == 2

    detail = c.get(f"/api/v1/plans/{plan['id']}").json()
    assert [x["seq"] for x in detail["acciones"]] == [1, 2]
    assert [p["id"] for p in c.get("/api/v1/plans").json()] == [plan["id"]]


@pytest.mark.parametrize(
    ("who", "action_status"),
    [("gerencia", 403), ("jefe", 201), ("resp", 403)],  # el jefe solo crea acciones (§2.1)
)
def test_others_cannot_manage_plans(db, org, login_as, who, action_status):
    plan = f.plan(db, org["sso"])
    c = login_as(org[who])
    body = {"departamento_id": org["sso"].id, "titulo": "X", "fecha_inicio": "2026-10-11", "fecha_fin": "2027-01-22"}
    assert c.post("/api/v1/plans", json=body).status_code == 403
    body = {"accion": "X", "fecha_limite": "2026-12-01", "responsable_id": org["resp"].id if who != "resp" else None}
    r = c.post(f"/api/v1/plans/{plan.id}/actions", json=body)
    assert r.status_code == action_status, r.text
    assert c.patch(f"/api/v1/plans/{plan.id}", json={"titulo": "Y"}).status_code == 403


def test_admin_without_membership_manages_plans_like_an_approver(db, org, login_as):
    """Acceso total (decisión del cliente, 2026-12-05): ve, crea y edita planes y acciones sin membresías."""
    plan = f.plan(db, org["sso"])
    c = login_as(org["admin"])
    assert [p["id"] for p in c.get("/api/v1/plans").json()] == [plan.id]
    detail = c.get(f"/api/v1/plans/{plan.id}").json()
    assert (detail["editable"], detail["acciones_creables"], detail["reprogramable"]) == (True, True, True)
    assert detail["responsable_obligatorio"] is False
    created = _new_plan(c, org)
    assert c.patch(f"/api/v1/plans/{created['id']}", json={"titulo": "Y"}).status_code == 200
    a = _new_action(c, plan.id, fecha_limite="2026-12-01", responsable_id=org["resp"].id)
    assert a["editable"] is True
    # Nunca responsable: ni de sí mismo ni en la lista de posibles
    r = c.post(
        f"/api/v1/plans/{plan.id}/actions",
        json={"accion": "X", "fecha_limite": "2026-12-01", "responsable_id": org["admin"].id},
    )
    assert r.status_code == 403
    people = c.get(f"/api/v1/plans/{plan.id}/responsables-posibles").json()
    assert org["admin"].id not in {x["id"] for x in people} and org["resp"].id in {x["id"] for x in people}


def test_shortcut_uses_plant_today(db, org, login_as, fixed_today):
    fixed_today(date(2027, 1, 31))
    c = login_as(org["coord"])
    plan = f.plan(db, org["sso"])
    assert _new_action(c, plan.id, plazo_meses=1)["fecha_limite"] == "2027-02-28"
    r = c.get("/api/v1/actions/plazo-sugerido", params={"meses": 3})
    assert r.json() == {"fecha_limite": "2027-04-30", "hoy_planta": "2027-01-31"}
    r = c.get("/api/v1/actions/plazo-sugerido", params={"meses": 1, "inicio": "2028-01-31"})
    assert r.json()["fecha_limite"] == "2028-02-29"
    assert c.get("/api/v1/actions/plazo-sugerido", params={"meses": 4}).status_code == 422


def test_create_needs_exactly_one_of_date_or_shortcut(db, org, login_as):
    c = login_as(org["coord"])
    plan = f.plan(db, org["sso"])
    url = f"/api/v1/plans/{plan.id}/actions"
    assert c.post(url, json={"accion": "X"}).status_code == 422
    assert c.post(url, json={"accion": "X", "fecha_limite": "2026-12-01", "plazo_meses": 1}).status_code == 422
    assert c.post(url, json={"accion": "X", "plazo_meses": 5}).status_code == 422


def test_due_date_change_requires_reason(db, org, login_as):
    c = login_as(org["coord"])
    plan = f.plan(db, org["sso"])
    a = _new_action(c, plan.id, fecha_limite="2026-12-01")
    url = f"/api/v1/actions/{a['id']}"
    r = c.patch(url, json={"fecha_limite": "2027-01-15"})
    assert r.status_code == 422 and "motivo" in r.json()["detail"]
    r = c.patch(url, json={"fecha_limite": "2027-01-15", "motivo": "Prórroga aprobada"})
    assert r.status_code == 200, r.text
    assert (r.json()["fecha_limite"], r.json()["fecha_limite_original"]) == ("2027-01-15", "2026-12-01")
    # la fecha original no se acepta en la petición
    assert c.patch(url, json={"fecha_limite_original": "2027-01-15"}).status_code == 422
    log = db.scalars(select(AuditLog).where(AuditLog.entity == "action", AuditLog.event == "update")).one()
    assert log.diff["motivo"] == "Prórroga aprobada"


def test_invalid_responsible_and_review_reassignment(db, org, login_as):
    c = login_as(org["coord"])
    plan = f.plan(db, org["sso"])
    url = f"/api/v1/plans/{plan.id}/actions"
    r = c.post(url, json={"accion": "X", "fecha_limite": "2026-12-01", "responsable_id": org["admin"].id})
    assert r.status_code == 422
    a = f.action(db, org["sso"], org["resp"], Status.EN_REVISION, plan=plan)
    r = c.patch(f"/api/v1/actions/{a.id}", json={"responsable_id": org["resp2"].id})
    assert r.status_code == 409


def test_responsible_updates_only_progress_of_own_action(db, org, login_as):
    plan = f.plan(db, org["sso"])
    a = _new_action(login_as(org["coord"]), plan.id, fecha_limite="2026-12-01", responsable_id=org["resp"].id)
    resp = login_as(org["resp"])
    r = resp.patch(f"/api/v1/actions/{a['id']}/avance", json={"avance": 60})
    assert r.status_code == 200 and r.json()["avance"] == 60
    assert resp.patch(f"/api/v1/actions/{a['id']}", json={"prioridad": "alta"}).status_code == 403
    assert resp.patch(f"/api/v1/actions/{a['id']}/avance", json={"avance": 101}).status_code == 422
    other = login_as(org["resp2"])
    assert other.patch(f"/api/v1/actions/{a['id']}/avance", json={"avance": 10}).status_code == 403


def test_close_plan_with_open_actions_is_409_with_list(db, org, login_as):
    c = login_as(org["coord"])
    plan = f.plan(db, org["sso"])
    a = f.action(db, org["sso"], org["resp"], plan=plan)
    r = c.patch(f"/api/v1/plans/{plan.id}", json={"estado": "cerrado"})
    assert r.status_code == 409
    assert [x["id"] for x in r.json()["acciones"]] == [a.id]


def test_plan_status_rules(db, org, login_as):
    c = login_as(org["coord"])
    plan = _new_plan(c, org, estado="borrador")
    url = f"/api/v1/plans/{plan['id']}"
    assert c.patch(url, json={"estado": "cerrado"}).status_code == 422  # borrador no se cierra
    assert c.patch(url, json={"estado": "activo"}).status_code == 200
    assert c.patch(url, json={"estado": "borrador"}).status_code == 422
    assert c.patch(url, json={"estado": "cerrado"}).json()["estado"] == "cerrado"
    assert c.patch(url, json={"estado": "activo"}).status_code == 422  # sin motivo
    r = c.patch(url, json={"estado": "activo", "motivo": "Reapertura por auditoría"})
    assert r.status_code == 200 and r.json()["estado"] == "activo"


def test_no_delete_endpoints(db, org, login_as):
    c = login_as(org["coord"])
    plan = f.plan(db, org["sso"])
    a = f.action(db, org["sso"], org["resp"], plan=plan)
    assert c.delete(f"/api/v1/plans/{plan.id}").status_code == 405
    assert c.delete(f"/api/v1/actions/{a.id}").status_code == 405
    db.expire_all()
    assert db.get(Action, a.id) is not None

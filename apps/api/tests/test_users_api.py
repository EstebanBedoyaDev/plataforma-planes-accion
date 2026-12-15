"""API de usuarios: rutas delgadas sobre app/services/users.py (403, 404, 409 con la lista de acciones)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import User
from tests import factories as f

FORBIDDEN = "No tienes permiso para realizar esta acción"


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
        "resp": f.user(db, memberships={sso: "responsable"}),
    }


def _new_user(**extra) -> dict:
    return {"email": "nueva@example.com", "nombre": "Persona Nueva", "rol_global": "usuario", **extra}


def _endpoints(target_id: int) -> list[tuple[str, str, dict | None]]:
    return [
        ("GET", "/api/v1/users", None),
        ("GET", f"/api/v1/users/{target_id}", None),
        ("POST", "/api/v1/users", _new_user()),
        ("PATCH", f"/api/v1/users/{target_id}", {"nombre": "Otro"}),
        ("PUT", f"/api/v1/users/{target_id}/departamentos", {"departamentos": []}),
        ("POST", f"/api/v1/users/{target_id}/desactivar", None),
        ("POST", f"/api/v1/users/{target_id}/reactivar", None),
        ("POST", f"/api/v1/users/{target_id}/invitacion", None),
    ]


def test_requires_session(db, org):
    for method, url, body in _endpoints(org["resp"].id):
        assert TestClient(app).request(method, url, json=body).status_code == 401, url


@pytest.mark.parametrize("who", ["jefe", "resp", "gerencia"])
def test_forbidden_for_jefe_responsable_and_gerencia(db, org, login_as, who):
    c = login_as(org[who])
    for method, url, body in _endpoints(org["resp"].id):
        r = c.request(method, url, json=body)
        assert (r.status_code, r.json()["detail"]) == (403, FORBIDDEN), url
    assert db.scalar(select(User).where(User.email == "nueva@example.com")) is None


@pytest.mark.parametrize("role", ["admin", "gerencia", "coordinador_planta"])
def test_coordinator_cannot_create_global_roles(db, org, login_as, role):
    r = login_as(org["coord"]).post("/api/v1/users", json=_new_user(rol_global=role))
    assert r.status_code == 403
    assert db.scalar(select(User).where(User.email == "nueva@example.com")) is None


def test_coordinator_creates_usuario_with_department_roles(db, org, login_as):
    body = _new_user(
        departamentos=[
            {"departamento_id": org["sso"].id, "rol": "responsable"},
            {"departamento_id": org["rh"].id, "rol": "jefe"},
        ]
    )
    r = login_as(org["coord"]).post("/api/v1/users", json=body)
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["usuario"]["email"] == "nueva@example.com"
    assert data["usuario"]["invitacion_pendiente"] is True
    assert data["usuario"]["activo"] is True
    assert [(d["codigo"], d["rol"]) for d in data["usuario"]["departamentos"]] == [
        ("RH", "jefe"),
        ("SSO", "responsable"),
    ]
    assert "/invitacion#" in data["enlace_invitacion"]
    assert data["vence"].endswith("Z") or data["vence"].endswith("+00:00")  # UTC explícito


def test_coordinator_cannot_edit_or_deactivate_an_admin(db, org, login_as):
    c = login_as(org["coord"])
    # Las cuentas de administrador no existen para quien no es administrador (404, decisión del 2026-11-29)
    assert c.patch(f"/api/v1/users/{org['admin'].id}", json={"nombre": "X"}).status_code == 404
    assert c.post(f"/api/v1/users/{org['admin'].id}/desactivar").status_code == 404
    assert c.patch(f"/api/v1/users/{org['gerencia'].id}", json={"nombre": "X"}).status_code == 403
    assert c.patch(f"/api/v1/users/{org['resp'].id}", json={"rol_global": "gerencia"}).status_code == 403


def test_admin_changes_global_role(db, org, login_as):
    r = login_as(org["admin"]).patch(f"/api/v1/users/{org['resp'].id}", json={"rol_global": "coordinador_planta"})
    assert r.status_code == 200, r.text
    assert r.json()["rol_global"] == "coordinador_planta"


def test_list_and_detail(db, org, login_as):
    c = login_as(org["coord"])
    r = c.get("/api/v1/users")
    assert r.status_code == 200
    # sin cuentas de administrador para quien no es administrador
    assert {u["id"] for u in r.json()} == {u.id for k, u in org.items() if k not in {"rh", "sso", "admin"}}
    assert "password_hash" not in r.text
    assert c.get(f"/api/v1/users/{org['jefe'].id}").json()["departamentos"][0]["rol"] == "jefe"
    assert c.get("/api/v1/users/9999").status_code == 404


def test_set_departments(db, org, login_as):
    r = login_as(org["coord"]).put(
        f"/api/v1/users/{org['resp'].id}/departamentos",
        json={"departamentos": [{"departamento_id": org["rh"].id, "rol": "consulta"}]},
    )
    assert r.status_code == 200, r.text
    assert [(d["codigo"], d["rol"]) for d in r.json()["departamentos"]] == [("RH", "consulta")]


def test_duplicate_department_in_body_is_422(db, org, login_as):
    dup = [{"departamento_id": org["rh"].id, "rol": "consulta"}, {"departamento_id": org["rh"].id, "rol": "jefe"}]
    r = login_as(org["coord"]).put(f"/api/v1/users/{org['resp'].id}/departamentos", json={"departamentos": dup})
    assert r.status_code == 422


def test_open_actions_conflict_lists_them(db, org, login_as):
    a = f.action(db, org["sso"], org["resp"])
    r = login_as(org["coord"]).post(f"/api/v1/users/{org['resp'].id}/desactivar")
    assert r.status_code == 409
    body = r.json()
    assert "acciones abiertas" in body["detail"]
    assert body["acciones"] == [{"id": a.id, "plan_id": a.plan_id, "plan": "Plan SSO", "seq": a.seq}]


def test_self_deactivation_is_409(db, org, login_as):
    f.user(db, "admin")
    r = login_as(org["admin"]).post(f"/api/v1/users/{org['admin'].id}/desactivar")
    assert r.status_code == 409
    assert "ti mismo" in r.json()["detail"]


def test_deactivate_then_reactivate(db, org, login_as):
    c = login_as(org["coord"])
    assert c.post(f"/api/v1/users/{org['resp'].id}/desactivar").json()["activo"] is False
    assert c.post(f"/api/v1/users/{org['resp'].id}/reactivar").json()["activo"] is True


def test_duplicate_email_is_409(db, org, login_as):
    r = login_as(org["admin"]).post("/api/v1/users", json=_new_user(email=org["resp"].email))
    assert r.status_code == 409


# ---------- permisos expuestos para la UI ----------

PERMISOS = {
    "admin": {  # lo del Aprobador más departamentos y usuarios (2026-12-05)
        "ver_planes": True,
        "gestionar_planes": True,
        "gestionar_departamentos": True,
        "gestionar_usuarios": True,
        "roles_globales_asignables": ["admin", "coordinador_planta", "gerencia", "usuario"],
        "roles_departamento_asignables": ["jefe", "responsable", "consulta"],
        "ver_tablero_areas": True,
        "ver_tablero_infraestructura": False,
        "ver_contratistas": True,
        "gestionar_contratistas": True,
        "temas_revision": ["legal", "laboral", "sso", "ambiental", "trazabilidad"],
        "ver_contratos": True,
        "gestionar_revisores": True,
        "ver_estado_correos": True,
        "exportar_contratistas": True,
        "revisa_contratistas_inicio": False,
    },
    "coord": {
        "ver_planes": True,
        "gestionar_planes": True,
        "gestionar_departamentos": False,
        "gestionar_usuarios": True,
        "roles_globales_asignables": [],
        "roles_departamento_asignables": ["jefe", "responsable", "consulta"],
        "ver_tablero_areas": True,
        "ver_tablero_infraestructura": False,
        "ver_contratistas": True,
        "gestionar_contratistas": True,
        "temas_revision": ["legal", "laboral", "sso", "ambiental", "trazabilidad"],
        "ver_contratos": True,
        "gestionar_revisores": True,
        "ver_estado_correos": True,
        "revisa_contratistas_inicio": True,  # coordinador de planta: recibe el aviso
        "exportar_contratistas": True,
    },
    "gerencia": {
        "ver_planes": True,
        "gestionar_planes": False,
        "gestionar_departamentos": False,
        "gestionar_usuarios": False,
        "roles_globales_asignables": [],
        "roles_departamento_asignables": [],
        "ver_tablero_areas": True,
        "ver_tablero_infraestructura": False,
        "ver_contratistas": False,
        "gestionar_contratistas": False,
        "temas_revision": [],
        "ver_contratos": False,
        "gestionar_revisores": False,
        "ver_estado_correos": False,
        "exportar_contratistas": False,
        "revisa_contratistas_inicio": False,
    },
    "resp": {
        "ver_planes": True,
        "gestionar_planes": False,
        "gestionar_departamentos": False,
        "gestionar_usuarios": False,
        "roles_globales_asignables": [],
        "roles_departamento_asignables": [],
        "ver_tablero_areas": True,
        "ver_tablero_infraestructura": False,
        "ver_contratistas": False,
        "gestionar_contratistas": False,
        "temas_revision": [],
        "ver_contratos": False,
        "gestionar_revisores": False,
        "ver_estado_correos": False,
        "exportar_contratistas": False,
        "revisa_contratistas_inicio": False,
    },
}


@pytest.mark.parametrize("who", list(PERMISOS))
def test_me_exposes_permissions_from_domain(db, org, login_as, who):
    r = login_as(org[who]).get("/api/v1/auth/me")
    assert r.status_code == 200
    assert r.json()["permisos"] == PERMISOS[who]


def test_gestionable_depends_on_who_asks(db, org, login_as):
    as_admin = {u["id"]: u["gestionable"] for u in login_as(org["admin"]).get("/api/v1/users").json()}
    assert all(as_admin.values())
    as_coord = {u["id"]: u["gestionable"] for u in login_as(org["coord"]).get("/api/v1/users").json()}
    assert as_coord[org["resp"].id] and as_coord[org["jefe"].id]
    assert not any(as_coord[org[k].id] for k in ("gerencia", "coord"))
    assert org["admin"].id not in as_coord


def test_gestionable_in_detail_and_create_responses(db, org, login_as):
    c = login_as(org["coord"])
    assert c.get(f"/api/v1/users/{org['gerencia'].id}").json()["gestionable"] is False
    r = c.post("/api/v1/users", json=_new_user(departamentos=[{"departamento_id": org["sso"].id, "rol": "jefe"}]))
    assert r.status_code == 201 and r.json()["usuario"]["gestionable"] is True


def test_desactivable_is_false_for_own_row(db, org, login_as):
    rows = {u["id"]: u for u in login_as(org["admin"]).get("/api/v1/users").json()}
    assert rows[org["admin"].id]["gestionable"] and not rows[org["admin"].id]["desactivable"]
    assert rows[org["resp"].id]["desactivable"]
    rows = {u["id"]: u for u in login_as(org["coord"]).get("/api/v1/users").json()}
    assert not rows[org["coord"].id]["desactivable"] and not rows[org["gerencia"].id]["desactivable"]
    assert rows[org["jefe"].id]["desactivable"]

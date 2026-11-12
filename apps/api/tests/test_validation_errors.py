"""422 de validación: en español, con {mensaje, errores: [{campo, detalle}]} y sin devolver nunca el valor recibido."""

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

from app.main import app, validation_error
from app.security import MAX_PASSWORD_LEN
from app.validation_errors import traducir
from tests import factories as f

SECRET = "ContraseñaSecreta-NoDebeSalir"


@pytest.fixture
def admin_client(db, login_as):
    return login_as(f.user(db, "admin"))


def _errores(r, campo: str | None) -> list[str]:
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["mensaje"] == "Datos no válidos"
    assert all(set(e) == {"campo", "detalle"} for e in body["errores"])
    return [e["detalle"] for e in body["errores"] if e["campo"] == campo]


def _login(body):
    return TestClient(app).post("/api/v1/auth/login", json=body)


def test_missing():
    assert _errores(_login({"email": "ana@example.com"}), "password") == ["Este campo es obligatorio"]


def test_string_too_short_empty_and_min_length(admin_client):
    assert _errores(_login({"email": "", "password": "x"}), "email") == ["Este campo no puede estar vacío"]
    r = admin_client.post("/api/v1/users", json={"email": "a", "nombre": "Persona"})
    assert _errores(r, "email") == ["Debe tener al menos 3 caracteres"]


def test_string_too_long_never_echoes_the_password():
    password = SECRET * (MAX_PASSWORD_LEN // len(SECRET) + 1)
    r = _login({"email": "ana@example.com", "password": password})
    assert _errores(r, "password") == [f"Debe tener como máximo {MAX_PASSWORD_LEN} caracteres"]
    assert SECRET not in r.text
    assert "input" not in r.text and "ctx" not in r.text


def test_invitation_password_too_long_is_not_echoed(db):
    password = SECRET * (MAX_PASSWORD_LEN // len(SECRET) + 1)
    r = TestClient(app).post("/api/v1/invitations/accept", json={"token": "t", "password": password})
    assert _errores(r, "password") == [f"Debe tener como máximo {MAX_PASSWORD_LEN} caracteres"]
    assert SECRET not in r.text


def test_enum_lists_options_without_echoing(admin_client):
    r = admin_client.post("/api/v1/users", json={"email": "n@example.com", "nombre": "N", "rol_global": "superadmin"})
    [detalle] = _errores(r, "rol_global")
    assert detalle.startswith("Valor no permitido. Opciones: ")
    assert "'usuario'" in detalle and " o " in detalle and " or " not in detalle
    assert "superadmin" not in r.text


def test_int_parsing_in_path_and_body(db, admin_client):
    assert _errores(admin_client.patch("/api/v1/departments/abc", json={}), "dept_id") == ["Debe ser un número entero"]
    body = {"email": "n@example.com", "nombre": "N", "departamentos": [{"departamento_id": "x", "rol": "jefe"}]}
    r = admin_client.post("/api/v1/users", json=body)
    assert _errores(r, "departamentos.0.departamento_id") == ["Debe ser un número entero"]


def test_value_error_of_our_rules_is_shown(db, admin_client):
    rh = f.dept(db, "RH")
    dup = [{"departamento_id": rh.id, "rol": "consulta"}, {"departamento_id": rh.id, "rol": "jefe"}]
    r = admin_client.post("/api/v1/users", json={"email": "n@example.com", "nombre": "N", "departamentos": dup})
    assert _errores(r, "departamentos") == ["Un departamento aparece más de una vez"]


def test_foreign_value_error_is_generic_and_not_echoed():
    class Body(BaseModel):
        clave: str

        @field_validator("clave")
        @classmethod
        def _check(cls, v: str) -> str:
            raise ValueError(f"valor rechazado: {v}")

    mini = FastAPI()
    mini.add_exception_handler(RequestValidationError, validation_error)

    @mini.post("/x")
    def _x(body: Body) -> None: ...

    r = TestClient(mini).post("/x", json={"clave": SECRET})
    assert _errores(r, "clave") == ["Valor no válido"]
    assert SECRET not in r.text


def test_json_invalid():
    r = TestClient(app).post("/api/v1/auth/login", content='{"email":', headers={"Content-Type": "application/json"})
    assert _errores(r, None) == ["El cuerpo de la petición no es un JSON válido"]


def test_greater_than_equal(admin_client):
    r = admin_client.post("/api/v1/departments", json={"codigo": "X", "nombre": "X", "dias_aviso": -1})
    assert _errores(r, "dias_aviso") == ["Debe ser mayor o igual que 0"]


def test_less_than_equal(admin_client):
    r = admin_client.post("/api/v1/departments", json={"codigo": "X", "nombre": "X", "dias_aviso": 366})
    assert _errores(r, "dias_aviso") == ["Debe ser menor o igual que 365"]


def test_query_date(admin_client):
    r = admin_client.get("/api/v1/actions/plazo-sugerido?meses=1&inicio=ayer")
    assert _errores(r, "inicio") == ["Debe ser una fecha válida (AAAA-MM-DD)"]
    assert "ayer" not in r.text


def test_query_enum(admin_client):
    r = admin_client.get("/api/v1/plans?estado=otro")
    assert _errores(r, "estado")[0].startswith("Valor no permitido. Opciones: ")
    assert "otro" not in r.text


def test_our_rule_on_memberships_put(db, admin_client):
    rh, target = f.dept(db, "RH"), f.user(db)
    dup = [{"departamento_id": rh.id, "rol": "consulta"}, {"departamento_id": rh.id, "rol": "jefe"}]
    r = admin_client.put(f"/api/v1/users/{target.id}/departamentos", json={"departamentos": dup})
    assert _errores(r, "departamentos") == ["Un departamento aparece más de una vez"]


def test_list_type(admin_client):
    r = admin_client.post("/api/v1/users", json={"email": "n@example.com", "nombre": "N", "departamentos": "x"})
    assert _errores(r, "departamentos") == ["Debe ser una lista"]


def test_other_types_get_generic_text(admin_client):
    r = admin_client.post("/api/v1/users", json={"email": "n@example.com", "nombre": "N", "departamentos": [5]})
    assert _errores(r, "departamentos.0") == ["Valor no válido"]


def test_traducir_strips_location_and_ignores_input_and_msg():
    errors = [
        {"type": "missing", "loc": ("query", "as_of"), "msg": "Field required", "input": None},
        {"type": "tipo_raro", "loc": ("body",), "msg": f"bad {SECRET}", "input": SECRET},
        {"type": "less_than_equal", "loc": ("body", "dias_aviso"), "ctx": {"le": 365}, "input": 999},
        {"type": "extra_forbidden", "loc": ("body", SECRET), "input": 1},
    ]
    assert traducir(errors) == [
        {"campo": "as_of", "detalle": "Este campo es obligatorio"},
        {"campo": None, "detalle": "Valor no válido"},
        {"campo": "dias_aviso", "detalle": "Debe ser menor o igual que 365"},
        {"campo": None, "detalle": "Campo no permitido"},
    ]

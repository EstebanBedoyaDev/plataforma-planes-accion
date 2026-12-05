"""Calendario de fechas límite (fase 6): GET /api/v1/calendario.

Solo lectura. Una entrada por acción de planes ACTIVOS de los departamentos que el actor ve (misma visibilidad que
Planes). La condición se calcula con "hoy" de la planta (`fixed_today`), nunca se guarda.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.domain.condition import Status
from app.main import app
from app.models import AuditLog, UserDepartment
from tests import factories as f

AS_OF = date(2026, 10, 11)
URL = "/api/v1/calendario"
OCT = {"desde": "2026-10-01", "hasta": "2026-10-31"}


def d(days: int) -> date:
    return AS_OF + timedelta(days=days)


@pytest.fixture
def org(db, fixed_today):
    fixed_today(AS_OF)
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    sso.warn_days = 5
    db.commit()
    return {
        "rh": rh,
        "sso": sso,
        "plan_rh": f.plan(db, rh),
        "plan_sso": f.plan(db, sso),
        "admin": f.user(db, "admin"),
        "admin_rh": f.user(db, "admin", {rh: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe_sso": f.user(db, memberships={sso: "jefe"}),
        "consulta_sso": f.user(db, memberships={sso: "consulta"}),
        "resp_sso": f.user(db, memberships={sso: "responsable"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


_DEFAULT = object()


def _act(db, org, dept="sso", *, due=AS_OF, status=Status.PENDIENTE, resp=_DEFAULT, plan=None, **dates):
    """`resp`: clave de `org`, None (sin responsable) o, por defecto, el responsable del departamento."""
    responsible = org[f"resp_{dept}"] if resp is _DEFAULT else (org[resp] if resp else None)
    a = f.action(db, org[dept], responsible, status, plan=plan or org[f"plan_{dept}"])
    a.due_date = a.original_due_date = due
    for field, value in dates.items():
        setattr(a, field, value)
    db.commit()
    return a


def _ids(client, **params) -> list[int]:
    r = client.get(URL, params={**OCT, **params})
    assert r.status_code == 200, r.text
    return [e["accion_id"] for e in r.json()["entradas"]]


@pytest.mark.parametrize(
    ("who", "sees"),
    [
        ("coord", {"rh", "sso"}),
        ("gerencia", {"rh", "sso"}),
        ("jefe_sso", {"sso"}),
        ("consulta_sso", {"sso"}),
        ("resp_sso", {"sso"}),
        ("resp_rh", {"rh"}),
        ("admin_rh", {"rh", "sso"}),  # acceso total, como el Aprobador (2026-12-05)
        ("admin", {"rh", "sso"}),
    ],
)
def test_visibility_by_role(db, org, login_as, who, sees):
    by_dept = {"rh": _act(db, org, "rh").id, "sso": _act(db, org, "sso").id}
    assert set(_ids(login_as(org[who]))) == {by_dept[x] for x in sees}


@pytest.mark.parametrize("status", ["borrador", "cerrado"])
def test_only_active_plans(db, org, login_as, status):
    other = f.plan(db, org["sso"], status=status)
    visible = _act(db, org).id
    _act(db, org, plan=other)
    assert _ids(login_as(org["coord"])) == [visible]


def test_member_who_lost_the_membership_sees_nothing(db, org, login_as):
    _act(db, org)
    db.execute(delete(UserDepartment).where(UserDepartment.user_id == org["resp_sso"].id))
    db.commit()
    assert _ids(login_as(org["resp_sso"])) == []


def test_range_is_inclusive_and_sorted(db, org, login_as):
    first = _act(db, org, due=date(2026, 10, 1))
    last = _act(db, org, "rh", due=date(2026, 10, 31))
    middle = _act(db, org, due=date(2026, 10, 15))
    _act(db, org, due=date(2026, 9, 30))
    _act(db, org, due=date(2026, 11, 1))
    assert _ids(login_as(org["coord"])) == [first.id, middle.id, last.id]


def test_department_filter_never_widens(db, org, login_as):
    sso = _act(db, org).id
    _act(db, org, "rh")
    coord = login_as(org["coord"])
    assert _ids(coord, departamento_id=org["sso"].id) == [sso]
    assert _ids(login_as(org["jefe_sso"]), departamento_id=org["rh"].id) == []


def test_only_mine(db, org, login_as):
    mine = _act(db, org, resp="resp_sso").id
    _act(db, org, resp="coord")
    client = login_as(org["resp_sso"])
    assert len(_ids(client)) == 2
    assert _ids(client, solo_mias=True) == [mine]
    assert _ids(login_as(org["consulta_sso"]), solo_mias=True) == []


def test_entry_shape_and_no_evidence_fields(db, org, login_as):
    a = _act(db, org, due=d(3))
    f.evidence(db, a, org["resp_sso"])
    body = login_as(org["coord"]).get(URL, params=OCT).json()
    assert body["hoy_planta"] == AS_OF.isoformat()
    assert (body["desde"], body["hasta"]) == (OCT["desde"], OCT["hasta"])
    (e,) = body["entradas"]
    assert e == {
        "accion_id": a.id,
        "plan_id": org["plan_sso"].id,
        "plan_titulo": "Plan SSO",
        "departamento": {"id": org["sso"].id, "codigo": "SSO", "nombre": "Departamento SSO", "tipo": "areas"},
        "seq": a.seq,
        "accion": "Actualizar el procedimiento",
        "fecha_limite": d(3).isoformat(),
        "estado": "pendiente",
        "condicion": "por_vencer",  # 3 días <= 5 días de aviso de SSO
        "dias_restantes": 3,
        "responsable": {"id": org["resp_sso"].id, "nombre": org["resp_sso"].full_name},
    }


def test_condition_is_computed_with_plant_today_and_department_threshold(db, org, login_as, fixed_today):
    late = _act(db, org, due=d(-1))
    due_today = _act(db, org, due=AS_OF)  # vence hoy: por vencer, no vencida
    soon_sso = _act(db, org, due=d(5))  # SSO avisa a 5 días
    far_sso = _act(db, org, due=d(6))
    soon_rh = _act(db, org, "rh", due=d(6))  # RH usa el valor por defecto (15)
    done_late = _act(db, org, due=d(-5), status=Status.COMPLETADA, submitted_at=d(-2), completed_at=d(-2))
    done = _act(db, org, due=d(-5), status=Status.COMPLETADA, submitted_at=d(-6), completed_at=d(-6))
    cancelled = _act(db, org, due=d(-3), status=Status.CANCELADA)
    unassigned = _act(db, org, due=d(10), resp=None)

    entries = {e["accion_id"]: e for e in login_as(org["coord"]).get(URL, params=OCT).json()["entradas"]}
    assert {i: e["condicion"] for i, e in entries.items()} == {
        late.id: "vencida",
        due_today.id: "por_vencer",
        soon_sso.id: "por_vencer",
        far_sso.id: "al_dia",
        soon_rh.id: "por_vencer",
        done_late.id: "cumplida_tarde",
        done.id: "cumplida",
        cancelled.id: "cancelada",
        unassigned.id: "al_dia",
    }
    assert entries[late.id]["dias_restantes"] == -1
    assert entries[due_today.id]["dias_restantes"] == 0
    assert entries[done.id]["dias_restantes"] is None
    assert entries[unassigned.id]["responsable"] is None

    fixed_today(d(1))  # al día siguiente cambia la condición: nunca se guarda
    entries = {e["accion_id"]: e for e in login_as(org["coord"]).get(URL, params=OCT).json()["entradas"]}
    assert entries[far_sso.id]["condicion"] == "por_vencer"


def test_without_range_returns_the_plant_month(db, org, login_as, fixed_today):
    fixed_today(date(2028, 2, 10))
    inside = _act(db, org, due=date(2028, 2, 29)).id
    _act(db, org, due=date(2028, 3, 1))
    body = login_as(org["coord"]).get(URL).json()
    assert (body["desde"], body["hasta"], body["hoy_planta"]) == ("2028-02-01", "2028-02-29", "2028-02-10")
    assert [e["accion_id"] for e in body["entradas"]] == [inside]


@pytest.mark.parametrize(
    "params",
    [
        {"desde": "2026-10-01"},  # solo uno de los dos
        {"hasta": "2026-10-31"},
        {"desde": "2026-10-31", "hasta": "2026-10-01"},  # al revés
        {"desde": "2026-01-01", "hasta": "2027-01-02"},  # 367 días: más de 12 meses
        {"desde": "2026-10-01", "hasta": "no-es-fecha"},
    ],
)
def test_invalid_range_is_422(db, org, login_as, params):
    r = login_as(org["coord"]).get(URL, params=params)
    assert r.status_code == 422
    assert "no-es-fecha" not in r.text


def test_twelve_months_is_allowed(db, org, login_as):
    r = login_as(org["coord"]).get(URL, params={"desde": "2026-01-01", "hasta": "2027-01-01"})  # 366 días
    assert r.status_code == 200


def test_requires_a_session(db, org):
    assert TestClient(app).get(URL, params=OCT).status_code == 401


def test_inactive_user_gets_401(db, org, login_as):
    _act(db, org)
    client = login_as(org["resp_sso"])
    org["resp_sso"].active = False
    db.commit()
    assert client.get(URL, params=OCT).status_code == 401


def test_reading_the_calendar_writes_nothing(db, org, login_as):
    _act(db, org)
    before = db.scalar(select(func.count(AuditLog.id)))
    login_as(org["coord"]).get(URL, params=OCT)
    assert db.scalar(select(func.count(AuditLog.id))) == before

"""Fase 8: fecha de finalización del plan y distrito/finca/categoría de la acción (reglas-negocio §1 y §2.3)."""

from datetime import date

import pytest
from sqlalchemy import select

from app.models import AuditLog
from app.services import actions as actions_svc
from app.services import plans as svc
from app.services.errors import Invalid
from tests import factories as f

AS_OF = f.AS_OF
END = date(2027, 1, 22)


def _audit(db, entity: str, event: str) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == entity, AuditLog.event == event)))


@pytest.fixture
def org(db):
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    return {
        "rh": rh,
        "sso": sso,
        "coord": f.user(db, "coordinador_planta"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "jefe_rh": f.user(db, memberships={rh: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "consulta": f.user(db, memberships={sso: "consulta"}),
        "gerencia": f.user(db, "gerencia"),
        "admin": f.user(db, "admin"),
    }


def _plan(db, org, **kw):
    kw = {"department_id": org["sso"].id, "title": "Plan SSO", "start_date": AS_OF, "end_date": END, **kw}
    return svc.create(db, org["coord"], **kw)


# ---------- fecha de finalización ----------


def test_end_date_is_required_on_new_plans(db, org):
    with pytest.raises(Invalid, match="finalización"):
        _plan(db, org, end_date=None)


def test_end_date_not_before_start(db, org):
    with pytest.raises(Invalid, match="finalización"):
        _plan(db, org, end_date=date(2026, 10, 10))
    assert _plan(db, org, end_date=AS_OF).end_date == AS_OF  # el mismo día vale


def test_end_date_in_create_and_update_audit(db, org):
    plan = _plan(db, org)
    [log] = _audit(db, "plan", "create")
    assert log.diff["end_date"] == [None, "2027-01-22"]
    svc.update(db, org["coord"], plan.id, {"end_date": date(2027, 2, 15)})
    [log] = _audit(db, "plan", "update")
    assert log.diff == {"end_date": ["2027-01-22", "2027-02-15"]}


def test_end_date_cannot_be_cleared_nor_before_start(db, org):
    plan = _plan(db, org)
    with pytest.raises(Invalid, match="finalización"):
        svc.update(db, org["coord"], plan.id, {"end_date": None})
    with pytest.raises(Invalid, match="finalización"):
        svc.update(db, org["coord"], plan.id, {"start_date": date(2027, 3, 1)})


def test_legacy_plan_without_end_date_still_editable(db, org):
    """Los planes anteriores a la fase 8 no tienen fecha de finalización: se pueden editar sin ponerla."""
    legacy = f.plan(db, org["sso"])
    svc.update(db, org["coord"], legacy.id, {"title": "Otro título"})
    assert legacy.end_date is None


def test_api_plan_fecha_fin(db, org, login_as):
    c = login_as(org["coord"])
    body = {"departamento_id": org["sso"].id, "titulo": "Plan", "fecha_inicio": "2026-10-11"}
    r = c.post("/api/v1/plans", json=body)
    assert r.status_code == 422
    r = c.post("/api/v1/plans", json={**body, "fecha_fin": "2027-01-22"})
    assert r.status_code == 201, r.text
    assert r.json()["fecha_fin"] == "2027-01-22"
    r = c.patch(f"/api/v1/plans/{r.json()['id']}", json={"fecha_fin": "2027-02-01"})
    assert r.status_code == 200, r.text
    assert r.json()["fecha_fin"] == "2027-02-01"


# ---------- distrito, finca y categoría ----------


def _action(db, org, plan, **kw):
    kw = {"action_text": "Reparar techo", "due_date": date(2026, 12, 15), **kw}
    return actions_svc.create(db, org["coord"], plan.id, today=AS_OF, **kw)


def test_grouping_fields_are_trimmed_and_audited(db, org):
    plan = _plan(db, org)
    a = _action(db, org, plan, district="  Norte ", farm="Finca   Uno", category="  ")
    assert (a.district, a.farm, a.category) == ("Norte", "Finca Uno", None)
    [log] = _audit(db, "action", "create")
    assert log.diff["district"] == [None, "Norte"]
    assert log.diff["farm"] == [None, "Finca Uno"]
    actions_svc.update(db, org["coord"], a.id, {"category": "Techos"})
    [log] = _audit(db, "action", "update")
    assert log.diff == {"category": [None, "Techos"]}


def test_api_grouping_too_long_is_422_by_field(db, org, login_as):
    plan = _plan(db, org)
    r = login_as(org["coord"]).post(
        f"/api/v1/plans/{plan.id}/actions", json={"accion": "X", "fecha_limite": "2026-12-01", "distrito": "x" * 101}
    )
    assert r.status_code == 422
    assert r.json()["errores"][0]["campo"] == "distrito"


def test_grouping_fields_max_length(db, org):
    plan = _plan(db, org)
    with pytest.raises(Invalid, match="100"):
        _action(db, org, plan, district="x" * 101)


def test_api_action_fields_and_past_plan_end_flag(db, org, login_as, fixed_today):
    fixed_today(AS_OF)
    c = login_as(org["coord"])
    plan = _plan(db, org)
    body = {"accion": "Reparar", "distrito": "Norte", "finca": "Finca Uno", "categoria": "Techos"}
    r = c.post(f"/api/v1/plans/{plan.id}/actions", json={**body, "fecha_limite": "2027-01-22"})
    assert r.status_code == 201, r.text
    got = r.json()
    assert (got["distrito"], got["finca"], got["categoria"], got["pasa_fin_plan"]) == (
        "Norte",
        "Finca Uno",
        "Techos",
        False,
    )
    # posterior al fin del plan: se guarda, pero la API lo marca para que la web lo advierta
    r = c.post(f"/api/v1/plans/{plan.id}/actions", json={**body, "fecha_limite": "2027-01-23"})
    assert r.status_code == 201, r.text
    assert r.json()["pasa_fin_plan"] is True
    r = c.patch(f"/api/v1/actions/{got['id']}", json={"distrito": None})
    assert r.status_code == 200, r.text
    assert r.json()["distrito"] is None


def test_suggestions_of_the_department(db, org, login_as):
    plan = _plan(db, org)
    other = _plan(db, org, title="Otro plan")
    rh = _plan(db, org, department_id=org["rh"].id)
    _action(db, org, plan, district="Norte", farm="Finca Uno", category="Techos", area="Ingeniería")
    _action(db, org, other, district="Sur", category="Techos", area="Contraloría")
    _action(db, org, rh, district="Oculto", area="Oculta")
    for who in ("coord", "jefe"):
        r = login_as(org[who]).get(f"/api/v1/plans/{plan.id}/sugerencias")
        assert r.status_code == 200, r.text
        assert r.json() == {
            "distritos": ["Norte", "Sur"],
            "fincas": ["Finca Uno"],
            "categorias": ["Techos"],
            "areas": ["Contraloría", "Ingeniería"],
        }
    assert login_as(org["consulta"]).get(f"/api/v1/plans/{plan.id}/sugerencias").status_code == 403
    assert login_as(org["jefe_rh"]).get(f"/api/v1/plans/{plan.id}/sugerencias").status_code == 404
    assert login_as(org["gerencia"]).get(f"/api/v1/plans/{plan.id}/sugerencias").status_code == 403
    assert login_as(org["admin"]).get(f"/api/v1/plans/{plan.id}/sugerencias").status_code == 404


# ---------- área (fase 8b) ----------


def test_area_is_cleaned_like_the_other_groupings_and_audited(db, org):
    plan = _plan(db, org)
    a = _action(db, org, plan, area="  Obra   civil ")
    assert a.area == "Obra civil"
    [log] = _audit(db, "action", "create")
    assert log.diff["area"] == [None, "Obra civil"]
    actions_svc.update(db, org["coord"], a.id, {"area": "   "})
    [log] = _audit(db, "action", "update")
    assert log.diff == {"area": ["Obra civil", None]}
    with pytest.raises(Invalid, match="El área admite como máximo 100"):
        _action(db, org, plan, area="x" * 101)


def test_api_area_in_and_out(db, org, login_as):
    plan = _plan(db, org)
    c = login_as(org["coord"])
    r = c.post(f"/api/v1/plans/{plan.id}/actions", json={"accion": "X", "fecha_limite": "2026-12-01", "area": "Ing"})
    assert r.status_code == 201, r.text
    assert r.json()["area"] == "Ing"
    r = c.patch(f"/api/v1/actions/{r.json()['id']}", json={"area": None})
    assert r.status_code == 200, r.text
    assert r.json()["area"] is None
    r = c.post(
        f"/api/v1/plans/{plan.id}/actions", json={"accion": "X", "fecha_limite": "2026-12-01", "area": "x" * 101}
    )
    assert r.status_code == 422
    assert r.json()["errores"][0]["campo"] == "area"

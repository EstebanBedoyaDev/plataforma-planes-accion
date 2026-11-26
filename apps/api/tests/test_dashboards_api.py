"""Tableros (fase 8, reglas-negocio §4): misma visibilidad que los indicadores, solo planes activos en los totales
de departamento y planta, filtros que nunca amplían lo visible y conteo regresivo con "hoy" de la planta."""

from datetime import date

import pytest
from sqlalchemy import select

from app.domain.condition import Status
from app.models import Action, AuditLog
from tests import factories as f

AS_OF = f.AS_OF  # 2026-10-11


def _act(
    db,
    plan,
    *,
    due,
    status=Status.PENDIENTE,
    priority="media",
    category=None,
    district=None,
    farm=None,
    completed=None,
    original=None,
):
    a = Action(
        plan_id=plan.id,
        seq=len(plan.actions) + 1 + db.query(Action).count(),
        action_text="Acción ficticia",
        due_date=due,
        original_due_date=original or due,
        status=status,
        priority=priority,
        category=category,
        district=district,
        farm=farm,
        completed_at=completed,
    )
    db.add(a)
    db.commit()
    return a


@pytest.fixture
def org(db, fixed_today):
    fixed_today(AS_OF)
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    infra = f.plan(db, sso, end_date=date(2026, 10, 20))
    infra.start_date = date(2026, 9, 1)
    _act(db, infra, due=date(2026, 10, 5), priority="alta", category="Techos", district="Norte", farm="Uno")  # vencida
    _act(db, infra, due=date(2026, 10, 15), priority="alta", category="Techos", district="Norte", farm="Dos")
    _act(
        db,
        infra,
        due=date(2026, 10, 1),
        status=Status.COMPLETADA,
        completed=date(2026, 9, 29),
        priority="baja",
        category="Letrinas",
        district="Sur",
        farm="Tres",
    )
    _act(db, infra, due=date(2026, 12, 1), status=Status.CANCELADA, category="Techos")
    rh_plan = f.plan(db, rh, end_date=date(2026, 12, 31))
    _act(db, rh_plan, due=date(2026, 11, 30), category="Capacitación", district="Norte")
    draft = f.plan(db, sso, status="borrador", end_date=date(2026, 10, 12))  # no cuenta en departamento ni planta
    _act(db, draft, due=date(2026, 10, 1), category="Techos")
    return {
        "rh": rh,
        "sso": sso,
        "infra": infra,
        "rh_plan": rh_plan,
        "draft": draft,
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "admin": f.user(db, "admin"),
        "jefe_sso": f.user(db, memberships={sso: "jefe"}),
        "consulta_rh": f.user(db, memberships={rh: "consulta"}),
    }


# ---------- por plan ----------


def test_plan_dashboard_totals_breakdowns_and_countdown(db, org, login_as):
    r = login_as(org["jefe_sso"]).get(f"/api/v1/plans/{org['infra'].id}/tablero")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["hoy_planta"] == "2026-10-11"
    # 9 <= 15 días de aviso; del 01/09 (inicio del plan) al 20/10: hoy (11/10) es el día 41 de 50
    assert body["conteo_regresivo"] == {
        "fecha": "2026-10-20",
        "dias": 9,
        "urgente": True,
        "inicio": "2026-09-01",
        "dia": 41,
        "total_dias": 50,
        "transcurrido": 0.82,
    }
    s = body["resumen"]
    assert s["por_estado"] == {"pendiente": 2, "completada": 1, "cancelada": 1}
    assert s["por_condicion"] == {"vencida": 1, "por_vencer": 1, "cumplida": 1, "cancelada": 1}
    assert s["indicadores"]["total"] == 3 and s["indicadores"]["cumplimiento_a_la_fecha"] == 0.5
    assert s["por_prioridad"] == [
        {"valor": "alta", "total": 2, "completadas": 0, "avance": 0.0},
        {"valor": "baja", "total": 1, "completadas": 1, "avance": 1.0},
    ]
    assert [(g["valor"], g["total"]) for g in s["por_categoria"]] == [("Techos", 2), ("Letrinas", 1)]
    assert body["opciones"] == {
        "distritos": ["Norte", "Sur"],
        "fincas": ["Dos", "Tres", "Uno"],
        "categorias": ["Letrinas", "Techos"],
    }
    weeks = s["serie_semanal"]
    assert weeks[0]["semana"] == "2026-08-31" and weeks[-1]["semana"] == "2026-10-19"
    assert weeks[-1]["cumplidas"] is None  # semana futura


def test_plan_dashboard_filters(db, org, login_as):
    c = login_as(org["coord"])
    s = c.get(f"/api/v1/plans/{org['infra'].id}/tablero?categoria=Techos&condicion=vencida").json()["resumen"]
    assert s["indicadores"]["total"] == 1 and s["por_condicion"] == {"vencida": 1}
    # las opciones de los filtros no cambian con el filtro
    body = c.get(f"/api/v1/plans/{org['infra'].id}/tablero?distrito=Sur").json()
    assert body["resumen"]["por_estado"] == {"completada": 1}
    assert body["opciones"]["distritos"] == ["Norte", "Sur"]
    assert c.get(f"/api/v1/plans/{org['infra'].id}/tablero?prioridad=urgente").status_code == 422


def test_plan_dashboard_without_end_date_uses_latest_open_due(db, org, login_as):
    legacy = f.plan(db, org["sso"])
    _act(db, legacy, due=date(2026, 11, 30))
    _act(db, legacy, due=date(2027, 1, 30), status=Status.COMPLETADA)
    body = login_as(org["coord"]).get(f"/api/v1/plans/{legacy.id}/tablero").json()
    assert body["fecha_fin"] is None
    assert body["conteo_regresivo"]["fecha"] == "2026-11-30"
    assert (body["conteo_regresivo"]["dias"], body["conteo_regresivo"]["urgente"]) == (50, False)
    assert (body["conteo_regresivo"]["dia"], body["conteo_regresivo"]["total_dias"]) == (1, 51)  # inicio = hoy


def test_plan_dashboard_visibility(db, org, login_as):
    assert login_as(org["consulta_rh"]).get(f"/api/v1/plans/{org['infra'].id}/tablero").status_code == 404
    assert login_as(org["admin"]).get(f"/api/v1/plans/{org['infra'].id}/tablero").status_code == 404
    assert login_as(org["gerencia"]).get(f"/api/v1/plans/{org['infra'].id}/tablero").status_code == 200


# ---------- departamento y planta ----------


def test_plant_dashboard_only_active_plans(db, org, login_as):
    r = login_as(org["gerencia"]).get("/api/v1/tablero")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["departamento"] is None
    assert body["resumen"]["indicadores"]["total"] == 4  # 3 de Infra (sin la cancelada) + 1 de RH; sin el borrador
    rows = {x["departamento"]["codigo"]: x for x in body["departamentos"]}
    assert (rows["SSO"]["planes_activos"], rows["SSO"]["indicadores"]["total"]) == (1, 3)
    assert rows["RH"]["conteo_regresivo"]["fecha"] == "2026-12-31"
    # la fecha de finalización más próxima de los planes activos (no la del borrador)
    assert body["conteo_regresivo"]["fecha"] == "2026-10-20"
    assert body["acciones_total"] == 5
    assert [a["fecha_limite"] for a in body["acciones"]][:2] == ["2026-10-01", "2026-10-05"]


def test_plant_dashboard_only_for_who_sees_all(db, org, login_as):
    for who in ("jefe_sso", "consulta_rh", "admin"):
        assert login_as(org[who]).get("/api/v1/tablero").status_code == 403


def test_department_dashboard_visibility_and_filters(db, org, login_as):
    c = login_as(org["jefe_sso"])
    body = c.get(f"/api/v1/tablero?departamento_id={org['sso'].id}").json()
    assert body["departamento"]["codigo"] == "SSO"
    assert [x["departamento"]["codigo"] for x in body["departamentos"]] == ["SSO"]
    assert body["resumen"]["indicadores"]["total"] == 3
    # otro departamento: 404, aunque el filtro lo pida
    assert c.get(f"/api/v1/tablero?departamento_id={org['rh'].id}").status_code == 404
    assert c.get("/api/v1/tablero?departamento_id=9999").status_code == 404
    filtered = c.get(f"/api/v1/tablero?departamento_id={org['sso'].id}&distrito=Norte").json()
    assert filtered["acciones_total"] == 2
    assert {a["condicion"] for a in filtered["acciones"]} == {"vencida", "por_vencer"}


def test_dashboards_write_nothing(db, org, login_as):
    c = login_as(org["coord"])
    c.get("/api/v1/tablero")
    c.get(f"/api/v1/plans/{org['infra'].id}/tablero")
    assert db.scalars(select(AuditLog)).all() == []


def test_scope_countdown_skips_past_end_dates(db, org, login_as):
    """Un plan activo con la finalización ya pasada no tapa a los siguientes: se muestra la próxima que no pasó."""
    past = f.plan(db, org["sso"], end_date=date(2026, 10, 1))
    _act(db, past, due=date(2026, 9, 30))
    body = login_as(org["coord"]).get(f"/api/v1/tablero?departamento_id={org['sso'].id}").json()
    assert body["conteo_regresivo"]["fecha"] == "2026-10-20"
    assert body["conteo_regresivo"]["inicio"] == "2026-09-01"  # el inicio del plan cuya finalización se muestra


def test_scope_countdown_all_past_shows_latest(db, org, login_as):
    org["infra"].end_date = date(2026, 10, 1)
    db.commit()
    body = login_as(org["coord"]).get(f"/api/v1/tablero?departamento_id={org['sso'].id}").json()
    c = body["conteo_regresivo"]
    assert (c["fecha"], c["dias"], c["urgente"]) == ("2026-10-01", -10, True)
    assert (c["inicio"], c["dia"], c["total_dias"]) == ("2026-09-01", 31, 31)  # terminó: no pasa del último día


def test_department_dashboard_for_admin_only_with_membership(db, org, login_as):
    support = f.user(db, "admin", {org["sso"]: "consulta"})
    assert login_as(support).get(f"/api/v1/tablero?departamento_id={org['sso'].id}").status_code == 200
    assert login_as(org["admin"]).get(f"/api/v1/tablero?departamento_id={org['sso'].id}").status_code == 404

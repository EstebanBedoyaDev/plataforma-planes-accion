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
    area=None,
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
        area=area,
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
    _act(
        db, infra, due=date(2026, 10, 5), priority="alta", category="Techos", district="Norte", farm="Uno", area="Obra"
    )  # vencida
    _act(
        db, infra, due=date(2026, 10, 15), priority="alta", category="Techos", district="Norte", farm="Dos", area="Obra"
    )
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
        area="Mantenimiento",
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
        "fin": "2026-10-21T05:59:59Z",  # 20/10 23:59:59 en la planta (America/Guatemala, UTC−6)
        "plan": {"id": body["plan_id"], "titulo": "Plan SSO"},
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
    assert s["indicadores"]["total"] == 3 and s["indicadores"]["cumplimiento_a_la_fecha"] == pytest.approx(1 / 3)
    assert s["por_prioridad"] == [
        {"valor": "alta", "total": 2, "completadas": 0, "avance": 0.0},
        {"valor": "baja", "total": 1, "completadas": 1, "avance": 1.0},
    ]
    assert [(g["valor"], g["total"]) for g in s["por_categoria"]] == [("Techos", 2), ("Letrinas", 1)]
    assert body["opciones"] == {
        "distritos": ["Norte", "Sur"],
        "fincas": ["Dos", "Tres", "Uno"],
        "categorias": ["Letrinas", "Techos"],
        "areas": ["Mantenimiento", "Obra"],
    }
    # distrito por % de avance (Sur 1/1 antes que Norte 0/2); sin grupo "sin dato" (la cancelada no tiene distrito)
    assert [(g["valor"], g["avance"]) for g in s["por_distrito"]] == [("Sur", 1.0), ("Norte", 0.0)]
    assert [(g["valor"], g["total"]) for g in s["por_area"]] == [("Obra", 2), ("Mantenimiento", 1)]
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


def test_scope_without_department_is_everything_the_actor_sees(db, org, login_as):
    """Fase 8b: sin `departamento_id`, la planta para quien ve todo y, para los demás, sus departamentos."""
    body = login_as(org["coord"]).get("/api/v1/tablero").json()
    assert body["alcance"] == "planta"
    body = login_as(org["jefe_sso"]).get("/api/v1/tablero").json()
    assert body["alcance"] == "departamentos" and body["departamento"] is None
    assert [x["departamento"]["codigo"] for x in body["departamentos"]] == ["SSO"]
    assert body["resumen"]["indicadores"]["total"] == 3
    both = f.user(db, memberships={org["sso"]: "consulta", org["rh"]: "consulta"})
    body = login_as(both).get("/api/v1/tablero").json()
    assert body["alcance"] == "departamentos"
    assert body["resumen"]["indicadores"]["total"] == 4
    assert [x["departamento"]["codigo"] for x in body["alcances"]] == ["RH", "SSO"]
    # sin ningún departamento visible
    assert login_as(org["admin"]).get("/api/v1/tablero").status_code == 403
    body = login_as(org["jefe_sso"]).get(f"/api/v1/tablero?departamento_id={org['sso'].id}").json()
    assert body["alcance"] == "departamento"


def test_area_options_list_every_visible_department(db, org, login_as):
    body = login_as(org["coord"]).get("/api/v1/tablero").json()
    got = {x["departamento"]["codigo"]: x["areas"] for x in body["alcances"]}
    assert got == {"RH": [], "SSO": ["Mantenimiento", "Obra"]}  # el borrador no aporta áreas
    body = login_as(org["consulta_rh"]).get("/api/v1/tablero").json()
    assert [x["departamento"]["codigo"] for x in body["alcances"]] == ["RH"]


def test_area_filter_reduces_numbers_rows_and_countdown(db, org, login_as):
    c = login_as(org["coord"])
    sso, rh = org["sso"].id, org["rh"].id
    body = c.get(f"/api/v1/tablero?areas={sso}:Obra").json()
    assert body["resumen"]["indicadores"]["total"] == 2
    assert [x["departamento"]["codigo"] for x in body["departamentos"]] == ["SSO"]
    assert body["acciones_total"] == 2
    # unión: un departamento entero + un área de otro
    body = c.get(f"/api/v1/tablero?areas={rh}&areas={sso}:Mantenimiento").json()
    assert body["resumen"]["indicadores"]["total"] == 2
    assert {x["departamento"]["codigo"] for x in body["departamentos"]} == {"RH", "SSO"}
    # solo RH: el conteo regresivo es el de RH, con sus días de aviso
    body = c.get(f"/api/v1/tablero?areas={rh}").json()
    assert body["conteo_regresivo"]["fecha"] == "2026-12-31"
    # opciones sin cambio con el filtro
    assert len(body["alcances"]) == 2
    # área que no existe: nada, sin error
    assert c.get(f"/api/v1/tablero?areas={sso}:Nada").json()["resumen"]["indicadores"]["total"] == 0


def test_area_filter_never_widens_visibility(db, org, login_as):
    c = login_as(org["jefe_sso"])
    assert c.get(f"/api/v1/tablero?areas={org['rh'].id}").status_code == 404
    assert c.get(f"/api/v1/tablero?areas={org['rh'].id}:Obra").status_code == 404
    assert c.get("/api/v1/tablero?areas=9999").status_code == 404
    r = c.get(f"/api/v1/tablero?departamento_id={org['sso'].id}&areas={org['rh'].id}")
    assert r.status_code == 404


@pytest.mark.parametrize("bad", ["abc", ":Obra", "-1", "1:", "1:" + "x" * 101])
def test_area_filter_bad_format_is_422_without_the_value(db, org, login_as, bad):
    r = login_as(org["coord"]).get("/api/v1/tablero", params={"areas": bad})
    assert r.status_code == 422
    assert bad not in r.text


def test_state_filter(db, org, login_as):
    c = login_as(org["coord"])
    s = c.get(f"/api/v1/plans/{org['infra'].id}/tablero?estado=pendiente").json()["resumen"]
    assert s["por_estado"] == {"pendiente": 2}
    assert c.get(f"/api/v1/plans/{org['infra'].id}/tablero?estado=otro").status_code == 422
    assert c.get("/api/v1/tablero?estado=completada").json()["acciones_total"] == 1


def test_plan_area_filter_and_no_options_without_areas(db, org, login_as):
    c = login_as(org["coord"])
    s = c.get(f"/api/v1/plans/{org['infra'].id}/tablero?area=Obra").json()["resumen"]
    assert s["indicadores"]["total"] == 2
    body = c.get(f"/api/v1/plans/{org['rh_plan'].id}/tablero").json()
    assert body["opciones"]["areas"] == []


def test_breakdowns_omit_departments_that_do_not_use_the_field(db, org, login_as):
    """Un departamento sin distrito no aparece como barra "Sin dato" en el tablero de planta."""
    agro = f.dept(db, "AGR")
    plan = f.plan(db, agro, end_date=date(2026, 12, 31))
    _act(db, plan, due=date(2026, 11, 1))
    s = login_as(org["coord"]).get("/api/v1/tablero").json()["resumen"]
    assert None not in [g["valor"] for g in s["por_distrito"]]
    assert None not in [g["valor"] for g in s["por_categoria"]]
    assert None not in [g["valor"] for g in s["por_area"]]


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


def test_scope_ignores_inactive_departments(db, org, login_as):
    old = f.dept(db, "OLD", active=False)
    plan = f.plan(db, old, end_date=date(2026, 12, 31))
    _act(db, plan, due=date(2026, 11, 1), area="Oculta")
    only_old = f.user(db, memberships={old: "consulta"})
    assert login_as(only_old).get("/api/v1/tablero").status_code == 403
    both = f.user(db, memberships={old: "consulta", org["sso"]: "consulta"})
    body = login_as(both).get("/api/v1/tablero").json()
    assert [x["departamento"]["codigo"] for x in body["alcances"]] == ["SSO"]
    assert [x["departamento"]["codigo"] for x in body["departamentos"]] == ["SSO"]
    assert login_as(org["coord"]).get(f"/api/v1/tablero?areas={old.id}").status_code == 404


def test_admin_with_membership_sees_only_their_department(db, org, login_as):
    support = f.user(db, "admin", {org["sso"]: "consulta"})
    body = login_as(support).get("/api/v1/tablero").json()
    assert body["alcance"] == "departamentos"
    assert [x["departamento"]["codigo"] for x in body["alcances"]] == ["SSO"]


def test_weekly_series_bounds_follow_the_area_filter(db, org, login_as):
    """Con el filtro, el eje de semanas va del inicio a la meta de los planes de los departamentos elegidos."""
    weeks = login_as(org["coord"]).get(f"/api/v1/tablero?areas={org['sso'].id}").json()["resumen"]["serie_semanal"]
    assert weeks[-1]["semana"] == "2026-10-19"  # meta de SSO (20/10), no la de RH (31/12)

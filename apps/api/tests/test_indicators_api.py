"""Condición calculada e indicadores por API (docs/reglas-negocio.md §3 y §4).

"Hoy" llega a los routers por `plant_today_dep`, que aquí se fija con `fixed_today`: nunca el reloj real.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.domain.condition import Status
from app.main import app
from app.models import Base
from tests import factories as f

AS_OF = date(2026, 10, 11)


def d(days: int) -> date:
    return AS_OF + timedelta(days=days)


@pytest.fixture
def org(db, fixed_today):
    fixed_today(AS_OF)
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    cal = f.dept(db, "CAL", active=False)
    return {
        "rh": rh,
        "sso": sso,
        "cal": cal,
        "plan": f.plan(db, sso),
        "admin": f.user(db, "admin"),
        "admin_rh": f.user(db, "admin", {rh: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "consulta": f.user(db, memberships={sso: "consulta"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


def _act(db, org, status=Status.PENDIENTE, *, due, start=None, submitted=None, completed=None, plan=None, dept="sso"):
    a = f.action(db, org[dept], org["resp"] if dept == "sso" else org["resp_rh"], status, plan=plan or org["plan"])
    a.due_date = a.original_due_date = due
    a.start_date, a.submitted_at, a.completed_at = start, submitted, completed
    db.commit()
    return a


def _detail(c: TestClient, plan_id: int) -> dict:
    r = c.get(f"/api/v1/plans/{plan_id}")
    assert r.status_code == 200, r.text
    return r.json()


def _action_out(c: TestClient, plan_id: int, action_id: int) -> dict:
    [a] = [x for x in _detail(c, plan_id)["acciones"] if x["id"] == action_id]
    return a


# ---------- condición de cada acción ----------

CASES = {
    "al_dia": ({"due": d(16)}, "al_dia", 16),
    "por_vencer_borde": ({"due": d(15)}, "por_vencer", 15),  # warn_days = 15 (por defecto) exactos
    "vence_hoy": ({"due": AS_OF}, "por_vencer", 0),
    "vencida": ({"status": Status.EN_PROGRESO, "due": d(-3)}, "vencida", -3),
    "revision_a_tiempo": ({"status": Status.EN_REVISION, "due": d(-5), "submitted": d(-6)}, "en_revision", -5),
    "revision_tarde": ({"status": Status.EN_REVISION, "due": d(-5), "submitted": d(-2)}, "vencida", -5),
    "cumplida": ({"status": Status.COMPLETADA, "due": d(-1), "submitted": d(-2), "completed": d(-2)}, "cumplida", None),
    "cumplida_tarde": (
        {"status": Status.COMPLETADA, "due": d(-1), "submitted": AS_OF, "completed": AS_OF},
        "cumplida_tarde",
        None,
    ),
    "cancelada": ({"status": Status.CANCELADA, "due": d(-30)}, "cancelada", None),
}


@pytest.mark.parametrize("case", list(CASES))
def test_condition_table_via_api(db, org, login_as, case):
    kwargs, condition, days = CASES[case]
    a = _act(db, org, **kwargs)
    out = _action_out(login_as(org["coord"]), org["plan"].id, a.id)
    assert (out["condicion"], out["dias_restantes"]) == (condition, days)


def test_threshold_follows_department_warn_days(db, org, login_as):
    a = _act(db, org, due=d(18))
    c = login_as(org["coord"])
    assert _action_out(c, org["plan"].id, a.id)["condicion"] == "al_dia"
    r = login_as(org["admin"]).patch(f"/api/v1/departments/{org['sso'].id}", json={"dias_aviso": 20})
    assert r.status_code == 200, r.text
    assert _action_out(c, org["plan"].id, a.id)["condicion"] == "por_vencer"


def test_condition_is_computed_with_injected_today_and_never_stored(db, org, login_as, fixed_today):
    a = _act(db, org, due=d(30))
    c = login_as(org["coord"])
    assert _action_out(c, org["plan"].id, a.id)["condicion"] == "al_dia"
    fixed_today(d(31))
    out = _action_out(c, org["plan"].id, a.id)
    assert (out["condicion"], out["dias_restantes"]) == ("vencida", -1)
    columns = {col.name for table in Base.metadata.tables.values() for col in table.columns}
    assert not columns & {"condition", "condicion"}


def test_expected_progress_only_on_open_actions(db, org, login_as):
    open_ = _act(db, org, Status.EN_PROGRESO, due=d(10), start=d(-10))
    done = _act(db, org, Status.COMPLETADA, due=d(10), start=d(-10), completed=d(-1))
    c = login_as(org["coord"])
    assert _action_out(c, org["plan"].id, open_.id)["avance_esperado"] == pytest.approx(0.5)
    assert _action_out(c, org["plan"].id, done.id)["avance_esperado"] is None


def test_my_actions_and_review_list_carry_condition(db, org, login_as):
    mine = _act(db, org, Status.EN_PROGRESO, due=d(-2))
    review = _act(db, org, Status.EN_REVISION, due=d(5), submitted=d(-1))
    f.evidence(db, review, org["resp"])
    [m] = [x for x in login_as(org["resp"]).get("/api/v1/actions/mias").json() if x["id"] == mine.id]
    assert (m["condicion"], m["dias_restantes"]) == ("vencida", -2)
    [r] = login_as(org["coord"]).get("/api/v1/actions/por-revisar").json()
    assert (r["id"], r["condicion"], r["dias_restantes"]) == (review.id, "en_revision", 5)


@pytest.mark.usefixtures("evidences_on")  # flujo con evidencias
def test_routers_use_injected_today(db, org, login_as):
    r = login_as(org["coord"]).get("/api/v1/actions/plazo-sugerido", params={"meses": 1})
    assert r.json()["hoy_planta"] == AS_OF.isoformat()
    a = _act(db, org, Status.EN_PROGRESO, due=d(5))
    f.evidence(db, a, org["resp"])
    r = login_as(org["resp"]).post(f"/api/v1/actions/{a.id}/transicion", json={"destino": "en_revision"})
    assert r.status_code == 200, r.text
    assert (r.json()["fecha_envio"], r.json()["condicion"]) == (AS_OF.isoformat(), "en_revision")


# ---------- indicadores del plan ----------


def _mixed_plan(db, org, plan=None):
    plan = plan or org["plan"]
    _act(db, org, Status.COMPLETADA, due=d(-10), submitted=d(-11), completed=d(-11), plan=plan)  # a tiempo
    _act(db, org, Status.COMPLETADA, due=d(-10), submitted=d(-8), completed=d(-8), plan=plan)  # tarde
    _act(db, org, due=d(-1), plan=plan)  # vencida
    _act(db, org, due=d(5), plan=plan)  # por vencer
    _act(db, org, Status.CANCELADA, due=d(-20), plan=plan)  # no cuenta
    return plan


def test_plan_indicators_in_list_and_detail(db, org, login_as):
    _mixed_plan(db, org)
    c = login_as(org["coord"])
    detail = _detail(c, org["plan"].id)
    [listed] = c.get("/api/v1/plans").json()
    for plan in (detail, listed):
        assert plan["hoy_planta"] == AS_OF.isoformat()
        ind = plan["indicadores"]
        assert {k: ind[k] for k in ("total", "completadas", "vencidas", "por_vencer", "en_revision")} == {
            "total": 4,
            "completadas": 2,
            "vencidas": 1,
            "por_vencer": 1,
            "en_revision": 0,
        }
        # completadas / total (2026-11-29): la tarde cuenta en cumplimiento, no en oportunidad; la cancelada en nada
        assert ind["cumplimiento_a_la_fecha"] == pytest.approx(0.5)
        assert "avance_plan" not in ind and "exigibles" not in ind
        assert ind["oportunidad"] == pytest.approx(0.5)


def test_plan_with_future_due_dates_counts_in_compliance(db, org, login_as):
    """Sin acciones vencidas el cumplimiento ya se calcula (antes "Sin exigibles"): 1 de 2 completadas."""
    _act(db, org, due=d(40))
    _act(db, org, Status.COMPLETADA, due=d(40), submitted=d(-1), completed=d(-1))
    ind = _detail(login_as(org["coord"]), org["plan"].id)["indicadores"]
    assert ind["total"] == 2 and ind["vencidas"] == 0
    assert ind["cumplimiento_a_la_fecha"] == 0.5


def test_plan_without_actions_has_null_ratios(db, org, login_as):
    _act(db, org, Status.CANCELADA, due=d(40))  # las canceladas no cuentan: total 0
    ind = _detail(login_as(org["coord"]), org["plan"].id)["indicadores"]
    assert ind["total"] == 0
    assert (ind["cumplimiento_a_la_fecha"], ind["oportunidad"]) == (None, None)


def test_plan_list_has_no_per_row_queries(db, org, login_as):
    c = login_as(org["coord"])
    engine = db.get_bind()

    def count_list_queries() -> int:
        n = 0

        def on_exec(*_):
            nonlocal n
            n += 1

        event.listen(engine, "before_cursor_execute", on_exec)
        try:
            assert c.get("/api/v1/plans").status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", on_exec)
        return n

    _mixed_plan(db, org)
    one = count_list_queries()
    for _ in range(4):
        _mixed_plan(db, org, plan=f.plan(db, org["sso"]))
    assert count_list_queries() == one


# ---------- GET /api/v1/indicadores ----------


@pytest.fixture
def plant(db, org):
    """SSO: un plan activo (1 vencida), uno en borrador y uno cerrado (fuera del total). RH: una completada."""
    _act(db, org, due=d(-1))
    _act(db, org, due=d(-1), plan=f.plan(db, org["sso"], status="borrador"))
    _act(db, org, Status.COMPLETADA, due=d(-1), completed=d(-2), plan=f.plan(db, org["sso"], status="cerrado"))
    _act(db, org, Status.COMPLETADA, due=d(-1), completed=d(-2), plan=f.plan(db, org["rh"]), dept="rh")
    return org


def _indicators(c: TestClient) -> dict:
    r = c.get("/api/v1/indicadores")
    assert r.status_code == 200, r.text
    return r.json()


def test_plant_total_uses_each_department_threshold(db, plant, login_as):
    plant["rh"].warn_days = 20
    db.commit()
    _act(db, plant, due=d(18), plan=f.plan(db, plant["rh"]), dept="rh")  # por vencer en RH (20), no en SSO (15)
    _act(db, plant, due=d(18))  # al día en SSO
    body = _indicators(login_as(plant["coord"]))
    by_code = {x["departamento"]["codigo"]: x["indicadores"]["por_vencer"] for x in body["departamentos"]}
    assert by_code == {"RH": 1, "SSO": 0}
    assert body["planta"]["por_vencer"] == 1


def test_department_indicators_only_count_active_plans(db, plant, login_as):
    body = _indicators(login_as(plant["coord"]))
    assert body["hoy_planta"] == AS_OF.isoformat()
    by_code = {x["departamento"]["codigo"]: x for x in body["departamentos"]}
    sso = by_code["SSO"]
    assert (sso["planes_activos"], sso["dias_aviso"]) == (1, 15)
    assert (sso["indicadores"]["total"], sso["indicadores"]["vencidas"]) == (1, 1)
    assert sso["indicadores"]["cumplimiento_a_la_fecha"] == 0.0
    assert by_code["RH"]["indicadores"]["cumplimiento_a_la_fecha"] == 1.0
    planta = body["planta"]
    assert (planta["total"], planta["completadas"], planta["vencidas"]) == (2, 1, 1)
    assert planta["cumplimiento_a_la_fecha"] == pytest.approx(0.5)


@pytest.mark.parametrize(
    ("who", "codes", "with_plant"),
    [
        ("coord", ["RH", "SSO"], True),  # departamentos activos; CAL (inactivo) no
        ("gerencia", ["RH", "SSO"], True),
        ("jefe", ["SSO"], False),
        ("consulta", ["SSO"], False),
        ("resp_rh", ["RH"], False),
        ("admin_rh", ["RH"], False),  # la membresía de soporte da lectura de ese departamento
        ("admin", [], False),  # sin membresías: nada
    ],
)
def test_indicators_visibility_by_role(db, plant, login_as, who, codes, with_plant):
    body = _indicators(login_as(plant[who]))
    assert sorted(x["departamento"]["codigo"] for x in body["departamentos"]) == codes
    assert (body["planta"] is not None) is with_plant


def test_indicators_require_session(db, plant):
    assert TestClient(app).get("/api/v1/indicadores").status_code == 401

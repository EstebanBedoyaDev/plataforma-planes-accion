"""Rediseño pedido por el cliente (2026-11-29; reglas-negocio §2.1 y §4.1): tipo de departamento (áreas o
infraestructura) y los dos tableros, filtro "en proceso", cuenta regresiva con instante de fin y plan, permisos de
tablero en /auth/me y lista de usuarios sin cuentas de administrador para quien no es administrador."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import get_settings, plant_end_of_day_utc
from app.domain import dashboard as dash
from app.domain.condition import ActionDates, Status
from app.models import AuditLog, Department
from tests import factories as f

AS_OF = f.AS_OF


@pytest.fixture
def org(db, fixed_today):
    fixed_today(AS_OF)
    rh, inf = f.dept(db, "RH"), f.dept(db, "INF")
    inf.kind = "infraestructura"
    db.commit()
    return {
        "rh": rh,
        "inf": inf,
        "plan_rh": f.plan(db, rh, end_date=AS_OF + timedelta(days=30)),
        "plan_inf": f.plan(db, inf, end_date=AS_OF + timedelta(days=60)),
        "admin": f.user(db, "admin"),
        "admin2": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe_rh": f.user(db, memberships={rh: "jefe"}),
        "jefe_inf": f.user(db, memberships={inf: "jefe"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


# ---------- tipo de departamento ----------


def test_new_department_is_areas_by_default(db, org, login_as):
    r = login_as(org["admin"]).post("/api/v1/departments", json={"codigo": "RSE", "nombre": "Responsabilidad social"})
    assert r.status_code == 201, r.text
    assert r.json()["tipo"] == "areas"
    r = login_as(org["admin"]).post(
        "/api/v1/departments", json={"codigo": "OBR", "nombre": "Obras", "tipo": "infraestructura"}
    )
    assert r.json()["tipo"] == "infraestructura"


def test_only_admin_changes_type_and_it_is_audited(db, org, login_as):
    url = f"/api/v1/departments/{org['rh'].id}"
    assert login_as(org["coord"]).patch(url, json={"tipo": "infraestructura"}).status_code == 403
    r = login_as(org["admin"]).patch(url, json={"tipo": "infraestructura"})
    assert r.status_code == 200, r.text
    assert r.json()["tipo"] == "infraestructura"
    db.expire_all()
    log = db.scalars(select(AuditLog).where(AuditLog.entity == "department", AuditLog.event == "update")).one()
    assert log.diff == {"kind": ["areas", "infraestructura"]}


def test_invalid_type(db, org, login_as):
    r = login_as(org["admin"]).patch(f"/api/v1/departments/{org['rh'].id}", json={"tipo": "otra"})
    assert r.status_code == 422


def test_department_ref_carries_type(db, org, login_as):
    plans = login_as(org["coord"]).get("/api/v1/plans").json()
    assert {p["departamento"]["codigo"]: p["departamento"]["tipo"] for p in plans} == {
        "RH": "areas",
        "INF": "infraestructura",
    }


# ---------- dos tableros ----------


def _scope(client, tipo=None, **params):
    if tipo:
        params["tipo"] = tipo
    r = client.get("/api/v1/tablero", params=params)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize(("tipo", "codes"), [(None, {"RH", "INF"}), ("areas", {"RH"}), ("infraestructura", {"INF"})])
def test_scope_dashboard_by_type(db, org, login_as, tipo, codes):
    d = _scope(login_as(org["coord"]), tipo)
    assert {r["departamento"]["codigo"] for r in d["departamentos"]} == codes


def test_scope_dashboard_type_without_departments_is_empty(db, org, login_as):
    f.action(db, org["rh"], org["resp_rh"], plan=org["plan_rh"])
    d = _scope(login_as(org["jefe_rh"]), "infraestructura")
    assert d["departamentos"] == []
    assert d["resumen"]["indicadores"]["total"] == 0
    assert d["conteo_regresivo"] is None


def test_me_reports_visible_dashboards(db, org, login_as):
    def boards(who):
        perms = login_as(org[who]).get("/api/v1/auth/me").json()["permisos"]
        return perms["ver_tablero_areas"], perms["ver_tablero_infraestructura"]

    assert boards("coord") == (True, True)
    assert boards("gerencia") == (True, True)
    assert boards("jefe_rh") == (True, False)
    assert boards("jefe_inf") == (False, True)
    assert boards("admin") == (True, True)  # acceso total, como el Aprobador (2026-12-05)


# ---------- "en proceso" ----------


def test_in_process_filter_matches_in_progress_and_in_review():
    def row(status):
        return dash.Row(ActionDates(status, None, AS_OF), AS_OF, 15)

    flt = dash.Filters(status="en_proceso")
    assert flt.match(row(Status.EN_PROGRESO), AS_OF)
    assert flt.match(row(Status.EN_REVISION), AS_OF)
    assert not flt.match(row(Status.PENDIENTE), AS_OF)
    assert not flt.match(row(Status.COMPLETADA), AS_OF)


def test_in_process_filter_in_api(db, org, login_as):
    f.action(db, org["rh"], org["resp_rh"], Status.EN_PROGRESO, plan=org["plan_rh"])
    f.action(db, org["rh"], org["resp_rh"], Status.EN_REVISION, plan=org["plan_rh"])
    f.action(db, org["rh"], org["resp_rh"], Status.PENDIENTE, plan=org["plan_rh"])
    d = _scope(login_as(org["coord"]), "areas", estado="en_proceso")
    assert d["resumen"]["indicadores"]["total"] == 2


# ---------- cuenta regresiva: instante de fin y plan ----------


@pytest.mark.parametrize(
    ("tz", "expected"),
    [
        ("America/Bogota", datetime(2026, 12, 1, 4, 59, 59, tzinfo=UTC)),
        ("America/Guatemala", datetime(2026, 12, 1, 5, 59, 59, tzinfo=UTC)),
    ],
)
def test_plant_end_of_day_utc(monkeypatch, tz, expected):
    monkeypatch.setattr(get_settings(), "plant_tz", tz)
    got = plant_end_of_day_utc(date(2026, 11, 30))
    assert got.utcoffset() == timedelta(0)
    assert got == expected


def test_countdown_has_end_instant_and_plan(db, org, login_as, monkeypatch):
    monkeypatch.setattr(get_settings(), "plant_tz", "America/Guatemala")
    c = _scope(login_as(org["coord"]))["conteo_regresivo"]
    assert c["fecha"] == (AS_OF + timedelta(days=30)).isoformat()
    assert c["fin"] == "2026-11-11T05:59:59Z"  # 10/11 23:59:59 en la planta (UTC−6)
    assert c["plan"] == {"id": org["plan_rh"].id, "titulo": org["plan_rh"].title}
    p = login_as(org["coord"]).get(f"/api/v1/plans/{org['plan_inf'].id}/tablero").json()["conteo_regresivo"]
    assert p["plan"]["id"] == org["plan_inf"].id


def test_countdown_tie_picks_lowest_plan_id(db, org, login_as):
    other = f.plan(db, org["rh"], end_date=org["plan_rh"].end_date)
    c = _scope(login_as(org["coord"]), "areas")["conteo_regresivo"]
    assert c["plan"]["id"] == min(org["plan_rh"].id, other.id)


# ---------- usuarios: sin cuentas de administrador para quien no es administrador ----------


def test_coordinator_does_not_get_admin_accounts(db, org, login_as):
    coord = login_as(org["coord"])
    ids = {u["id"] for u in coord.get("/api/v1/users").json()}
    assert org["admin"].id not in ids and org["coord"].id in ids
    assert coord.get(f"/api/v1/users/{org['admin'].id}").status_code == 404
    assert coord.post(f"/api/v1/users/{org['admin'].id}/desactivar").status_code == 404


def test_admin_gets_admin_accounts(db, org, login_as):
    ids = {u["id"] for u in login_as(org["admin"]).get("/api/v1/users").json()}
    assert {org["admin"].id, org["admin2"].id} <= ids


def test_kind_column_default(db):
    d = Department(code="X", name="X")
    db.add(d)
    db.commit()
    db.refresh(d)
    assert d.kind == "areas"


# ---------- bordes (revisión de dominio) ----------


def test_summary_gives_in_process_count_and_groups(db, org, login_as):
    f.action(db, org["rh"], org["resp_rh"], Status.EN_PROGRESO, plan=org["plan_rh"])
    f.action(db, org["rh"], org["resp_rh"], Status.EN_REVISION, plan=org["plan_rh"])
    f.action(db, org["rh"], org["resp_rh"], Status.PENDIENTE, plan=org["plan_rh"])
    s = _scope(login_as(org["coord"]), "areas")["resumen"]
    assert s["en_proceso"] == 2
    assert s["grupos_estado"] == {"en_proceso": ["en_progreso", "en_revision"]}


def test_countdown_due_today(db, org, login_as):
    org["plan_rh"].end_date = AS_OF
    db.commit()
    c = _scope(login_as(org["coord"]), "areas")["conteo_regresivo"]
    assert c["dias"] == 0
    assert c["fin"] == "2026-10-12T05:59:59Z"  # 11/10 23:59:59 en la planta (UTC−6)


def test_countdown_all_past_tie_picks_lowest_plan_id(db, org, login_as):
    past = AS_OF - timedelta(days=3)
    org["plan_rh"].end_date = past
    other = f.plan(db, org["rh"], end_date=past)
    db.commit()
    c = _scope(login_as(org["coord"]), "areas")["conteo_regresivo"]
    assert c["dias"] == -3
    assert c["plan"]["id"] == min(org["plan_rh"].id, other.id)


def test_department_of_other_type_is_empty(db, org, login_as):
    d = _scope(login_as(org["coord"]), "infraestructura", departamento_id=org["rh"].id)
    assert d["departamentos"] == [] and d["conteo_regresivo"] is None


def test_jefe_never_gets_a_plan_he_cannot_see_in_the_countdown(db, org, login_as):
    org["plan_inf"].end_date = AS_OF + timedelta(days=1)  # el más próximo de la planta es de INF
    db.commit()
    c = _scope(login_as(org["jefe_rh"]))["conteo_regresivo"]
    assert c["plan"]["id"] == org["plan_rh"].id


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        ("patch", "", {"nombre": "X"}),
        ("put", "/departamentos", {"departamentos": []}),
        ("post", "/restablecer-contrasena", {"comentario": "Olvidó la contraseña (prueba)"}),
        ("post", "/invitacion", None),
        ("post", "/reactivar", None),
    ],
)
def test_admin_accounts_are_404_for_every_action(db, org, login_as, method, suffix, body):
    c = login_as(org["coord"])
    r = getattr(c, method)(f"/api/v1/users/{org['admin'].id}{suffix}", **({"json": body} if body else {}))
    assert r.status_code == 404

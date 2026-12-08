"""Compromisos de contratistas como plan de acción (decisión del cliente, 2026-12-08; reglas-negocio §11.9).
Datos ficticios (@example.com)."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.domain import contractor_commitments as cc
from app.models import Action, AuditLog, Comment, ContractorCommitment, Department, Notification, Plan, UserDepartment
from tests import factories as f
from tests.test_contractor_answers_api import BASE, FICHA, _answer, _flagged, _req, _upload

TODAY = date(2026, 12, 8)
COMPANY = "Empresa Distintiva 5531"
PROMISE = TODAY + timedelta(days=40)


@pytest.fixture
def org(db, fixed_today):
    fixed_today(TODAY)
    rh = f.dept(db, "RH")
    return {
        "rh": rh,
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "gestora": _flagged(db, f.user(db, "usuario", name="Gestora Ficticia"), manager=True),
        "rev_legal": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("legal",)),
        "rev_sso": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("sso",)),
        "plain": f.user(db, "usuario"),
    }


def _contractor(client, **over) -> int:
    body = {
        "nombre": COMPANY,
        "categorias": ["transporte_fruta", "riego"],
        "finca": "Finca Ficticia",
        **FICHA,
        **over,
    }
    r = client.post(BASE, json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _configure(login_as, org) -> dict:
    r = login_as(org["coord"]).put(f"{BASE}/compromisos/responsable", json={"usuario_id": org["gestora"].id})
    assert r.status_code == 200, r.text
    return r.json()


def _accept(login_as, org, cid, key, reviewer="rev_legal"):
    g = login_as(org["gestora"])
    sid = _req(g.get(f"{BASE}/{cid}").json(), key)["envio"]["id"]
    r = login_as(org[reviewer]).post(f"{BASE}/envios/{sid}/aceptar")
    assert r.status_code == 200, r.text
    return sid


def _no(login_as, org, cid, key="legal.patente", promise=PROMISE, reviewer="rev_legal"):
    g = login_as(org["gestora"])
    assert _answer(g, cid, key, "no", compromiso=promise.isoformat()).status_code == 200
    return _accept(login_as, org, cid, key, reviewer)


def _actions(db) -> list[Action]:
    db.expire_all()
    return list(db.scalars(select(Action).join(ContractorCommitment).order_by(Action.id)))


# ---------- configuración ----------


def test_choosing_the_responsible_creates_department_plan_and_membership(db, org, login_as):
    out = _configure(login_as, org)
    assert out["responsable"] == {"id": org["gestora"].id, "nombre": "Gestora Ficticia"}
    dept = db.scalars(select(Department).where(Department.kind == "contratistas")).one()
    assert (dept.code, dept.name, dept.active) == ("CONTR", "Contratistas", True)
    plan = db.get(Plan, out["plan_id"])
    assert (plan.title, plan.status, plan.start_date, plan.end_date) == (
        "Compromisos de contratistas",
        "activo",
        TODAY,
        date(2027, 12, 31),
    )
    member = db.scalars(select(UserDepartment).where(UserDepartment.user_id == org["gestora"].id)).one()
    assert (member.department_id, member.role) == (dept.id, "responsable")
    events = {(a.entity, a.event) for a in db.scalars(select(AuditLog))}
    assert {("department", "create"), ("plan", "create"), ("user", "memberships_change")} <= events
    assert ("contractor_settings", "update") in events
    # Una segunda vez no duplica nada
    _configure(login_as, org)
    assert db.scalar(select(Department.id).where(Department.kind == "contratistas")) == dept.id
    assert len(db.scalars(select(Plan).where(Plan.department_id == dept.id)).all()) == 1


@pytest.mark.parametrize("who", ["gestora", "gerencia", "rev_legal"])
def test_only_the_approver_chooses_the_responsible(db, org, login_as, who):
    r = login_as(org[who]).put(f"{BASE}/compromisos/responsable", json={"usuario_id": org["gestora"].id})
    assert r.status_code == 403


@pytest.mark.parametrize("who", ["plain", "admin", "rev_legal"])
def test_responsible_must_be_an_active_manager(db, org, login_as, who):
    r = login_as(org["coord"]).put(f"{BASE}/compromisos/responsable", json={"usuario_id": org[who].id})
    assert r.status_code == 422


def test_candidates_are_active_managers(db, org, login_as):
    out = login_as(org["admin"]).get(f"{BASE}/compromisos/responsable").json()
    assert [c["id"] for c in out["candidatos"]] == [org["gestora"].id]
    assert out["responsable"] is None and out["plan_id"] is None


# ---------- el «No» aceptado crea la acción ----------


def test_accepted_no_creates_the_action(db, org, login_as):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    (a,) = _actions(db)
    assert a.finding == f"{COMPANY}: falta Patente de comercio"
    assert a.action_text == "Presentar Patente de comercio"
    assert (a.due_date, a.original_due_date, a.start_date) == (PROMISE, PROMISE, TODAY)
    assert (a.category, a.area, a.farm) == ("Legal", "Transporte de Fruta, Riego", "Finca Ficticia")
    assert (a.status, a.responsible_id) == ("pendiente", org["gestora"].id)
    assert db.scalars(select(Notification).where(Notification.action_id == a.id)).one().kind == "asignada"
    # Un segundo «No» con la misma fecha no crea otra ni la cambia
    _no(login_as, org, cid)
    assert len(_actions(db)) == 1


def test_without_responsible_the_action_is_unassigned_and_the_plan_is_created(db, org, login_as):
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    (a,) = _actions(db)
    assert a.responsible_id is None
    assert a.plan.department.kind == "contratistas"
    # Al elegir la gestora, se le pasa
    _configure(login_as, org)
    db.expire_all()
    assert db.get(Action, a.id).responsible_id == org["gestora"].id


def test_new_no_with_another_date_reschedules(db, org, login_as):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    later = PROMISE + timedelta(days=20)
    _no(login_as, org, cid, promise=later)
    (a,) = _actions(db)
    assert (a.due_date, a.original_due_date) == (later, PROMISE)
    log = db.scalars(
        select(AuditLog).where(AuditLog.entity == "action", AuditLog.entity_id == a.id, AuditLog.event == "update")
    ).one()
    assert log.diff["motivo"] == cc.RESCHEDULE_REASON
    kinds = [n.kind for n in db.scalars(select(Notification).where(Notification.action_id == a.id))]
    assert kinds == ["asignada", "fecha_cambiada"]


def test_accepted_yes_completes_the_action_with_the_reviewer(db, org, login_as):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    _upload(login_as(org["gestora"]), cid, "legal.patente")
    _accept(login_as, org, cid, "legal.patente")
    (a,) = _actions(db)
    assert (a.status, a.progress_pct, a.completed_at, a.completion_note) == (
        "completada",
        100,
        TODAY,
        "Verificado en Contratistas",
    )
    log = db.scalars(
        select(AuditLog).where(AuditLog.entity == "action", AuditLog.entity_id == a.id, AuditLog.event == "transition")
    ).one()
    assert log.user_id == org["rev_legal"].id and log.diff["status"] == ["pendiente", "completada"]


def test_accepted_na_cancels_the_action(db, org, login_as):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    g = login_as(org["gestora"])
    assert _answer(g, cid, "legal.patente", "na", nota="Ya no aplica (prueba)").status_code == 200
    _accept(login_as, org, cid, "legal.patente")
    (a,) = _actions(db)
    assert a.status == "cancelada"
    assert db.scalars(select(Comment).where(Comment.action_id == a.id)).one().body == cc.CANCEL_NA


def test_reopened_no_cancels_and_a_new_no_creates_another(db, org, login_as):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    sid = _no(login_as, org, cid)
    r = login_as(org["coord"]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "Fecha mal puesta (prueba)"})
    assert r.status_code == 200, r.text
    (a,) = _actions(db)
    assert a.status == "cancelada"
    assert db.scalars(select(Comment).where(Comment.action_id == a.id)).one().body == cc.CANCEL_REOPENED
    _no(login_as, org, cid)
    first, second = _actions(db)
    assert (first.status, second.status) == ("cancelada", "pendiente")


def test_reopened_yes_keeps_the_completed_action(db, org, login_as):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    _upload(login_as(org["gestora"]), cid, "legal.patente")
    sid = _accept(login_as, org, cid, "legal.patente")
    login_as(org["coord"]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "x"})
    assert [a.status for a in _actions(db)] == ["completada"]


def test_deactivating_the_contractor_cancels(db, org, login_as):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    assert login_as(org["gestora"]).post(f"{BASE}/{cid}/desactivar").status_code == 200
    (a,) = _actions(db)
    assert a.status == "cancelada"
    assert db.scalars(select(Comment).where(Comment.action_id == a.id)).one().body == cc.CANCEL_INACTIVE


def test_requirement_that_stops_applying_cancels(db, org, login_as):
    _configure(login_as, org)
    g = login_as(org["gestora"])
    cid = _contractor(g)  # 5 trabajadores: aplica el Plan de Prevención
    _no(login_as, org, cid, key="sso.plan_prevencion", reviewer="rev_sso")
    assert g.patch(f"{BASE}/{cid}", json={"trabajadores_asignados": 15}).status_code == 200
    (a,) = _actions(db)
    assert a.status == "cancelada"
    assert db.scalars(select(Comment).where(Comment.action_id == a.id)).one().body == cc.CANCEL_NOT_APPLICABLE


def test_audit_of_commitment_actions_never_has_the_finding_or_action_text(db, org, login_as):
    """Ajuste del usuario (2026-12-08): el hallazgo lleva el nombre de la empresa (en comedores, de una persona)."""
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    sid = _no(login_as, org, cid, promise=PROMISE + timedelta(days=5))  # reprogramar
    assert login_as(org["coord"]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "x"}).status_code == 200
    _no(login_as, org, cid)  # otra
    _upload(login_as(org["gestora"]), cid, "legal.patente")
    _accept(login_as, org, cid, "legal.patente")  # cerrar
    ids = [a.id for a in _actions(db)]
    logs = list(db.scalars(select(AuditLog).where(AuditLog.entity == "action", AuditLog.entity_id.in_(ids))))
    assert {log.event for log in logs} == {"create", "update", "transition"}
    for log in logs:
        text = str(log.diff)
        assert COMPANY not in text and "Patente de comercio" not in text, log.diff
        assert "finding" not in log.diff and "action_text" not in log.diff
        assert log.diff["contractor_id"] == cid and log.diff["requirement_key"] == "legal.patente"


# ---------- fuera de indicadores y de gerencia ----------


def test_commitments_are_out_of_indicators_and_scope_dashboard(db, org, login_as):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    coord = login_as(org["coord"])
    codes = [d["departamento"]["codigo"] for d in coord.get("/api/v1/indicadores").json()["departamentos"]]
    assert "CONTR" not in codes and "RH" in codes
    assert coord.get("/api/v1/indicadores").json()["planta"]["total"] == 0
    board = coord.get("/api/v1/tablero").json()
    assert board["acciones_total"] == 0
    assert all(d["departamento"]["codigo"] != "CONTR" for d in board["departamentos"])


def test_gerencia_without_flag_does_not_see_the_plan(db, org, login_as):
    plan_id = _configure(login_as, org)["plan_id"]
    ger = login_as(org["gerencia"])
    assert ger.get(f"/api/v1/plans/{plan_id}").status_code == 404
    assert all(p["id"] != plan_id for p in ger.get("/api/v1/plans").json())
    assert login_as(org["coord"]).get(f"/api/v1/plans/{plan_id}").status_code == 200
    assert login_as(org["gestora"]).get(f"/api/v1/plans/{plan_id}").status_code == 200
    _flagged(db, org["gerencia"], reviewer=True)
    assert login_as(org["gerencia"]).get(f"/api/v1/plans/{plan_id}").status_code == 200


def test_admin_cannot_set_or_change_the_contractors_kind(db, org, login_as):
    _configure(login_as, org)
    admin = login_as(org["admin"])
    r = admin.post("/api/v1/departments", json={"codigo": "XX", "nombre": "X", "tipo": "contratistas"})
    assert r.status_code == 422
    dept = db.scalars(select(Department).where(Department.kind == "contratistas")).one()
    assert admin.patch(f"/api/v1/departments/{dept.id}", json={"tipo": "areas"}).status_code == 409
    listed = {d["codigo"]: d["tipo"] for d in admin.get("/api/v1/departments").json()}
    assert listed["CONTR"] == "contratistas"


# ---------- resumen del módulo ----------


def test_module_summary_counts_open_due_soon_and_overdue(db, org, login_as, fixed_today):
    _configure(login_as, org)
    g = login_as(org["gestora"])
    cid = _contractor(g)
    _no(login_as, org, cid, promise=TODAY + timedelta(days=5))  # por vencer (aviso de 15 días)
    _no(login_as, org, cid, key="legal.rtu", promise=TODAY + timedelta(days=60))
    s = login_as(org["gestora"]).get(f"{BASE}/resumen").json()["compromisos"]
    plan_id = db.scalar(select(Plan.id).join(Department).where(Department.kind == "contratistas"))
    assert s == {"abiertos": 2, "por_vencer": 1, "vencidos": 0, "plan_id": plan_id}
    fixed_today(TODAY + timedelta(days=6))
    s = login_as(org["gestora"]).get(f"{BASE}/resumen").json()["compromisos"]
    assert (s["abiertos"], s["vencidos"]) == (2, 1)
    # Quien solo revisa ve los números, pero no el enlace al plan (no lo ve)
    assert login_as(org["rev_legal"]).get(f"{BASE}/resumen").json()["compromisos"]["plan_id"] is None


# ---------- ajustes de la revisión de dominio ----------


def test_accepted_after_the_promise_date_never_starts_after_its_due_date(db, org, login_as, fixed_today):
    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    g = login_as(org["gestora"])
    _answer(g, cid, "legal.patente", "no", compromiso=(TODAY + timedelta(days=2)).isoformat())
    fixed_today(TODAY + timedelta(days=5))  # se acepta cuando la fecha ya pasó
    _accept(login_as, org, cid, "legal.patente")
    (a,) = _actions(db)
    assert a.start_date == a.due_date == TODAY + timedelta(days=2)


def test_the_responsible_does_not_accept_her_own_commitment(db, org, login_as):
    """Nadie cierra, cancela ni reprograma su propia acción (regla 2): aunque sea revisora del tema."""
    _flagged(db, org["gestora"], manager=True, reviewer=True, topics=("legal",))
    _configure(login_as, org)
    cid = _contractor(login_as(org["coord"]))  # lo envía otra persona
    c = login_as(org["coord"])
    _answer(c, cid, "legal.patente", "no", compromiso=PROMISE.isoformat())
    sid = _req(c.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    assert login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 200
    _upload(c, cid, "legal.patente")
    sid = _req(c.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    assert login_as(org["gestora"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 403
    assert [a.status for a in _actions(db)] == ["pendiente"]
    # Rechazar sí puede (no toca la acción)
    r = login_as(org["gestora"]).post(f"{BASE}/envios/{sid}/rechazar", json={"motivo": "Ilegible"})
    assert r.status_code == 200


def test_removing_the_responsible_does_not_create_anything(db, org, login_as):
    r = login_as(org["coord"]).put(f"{BASE}/compromisos/responsable", json={"usuario_id": None})
    assert r.status_code == 200 and r.json()["responsable"] is None
    assert db.scalar(select(Department.id).where(Department.kind == "contratistas")) is None
    _configure(login_as, org)
    out = login_as(org["coord"]).put(f"{BASE}/compromisos/responsable", json={"usuario_id": None}).json()
    assert out["responsable"] is None and out["plan_id"] is not None


def test_a_responsible_who_lost_the_flag_is_not_shown(db, org, login_as):
    _configure(login_as, org)
    org["gestora"].contractor_manager = False
    db.commit()
    out = login_as(org["coord"]).get(f"{BASE}/compromisos/responsable").json()
    assert out["responsable"] is None


def test_weekly_summaries_and_evolution_leave_commitments_out(db, org, login_as):
    from app.services import alerts

    _configure(login_as, org)
    cid = _contractor(login_as(org["gestora"]))
    _no(login_as, org, cid)
    dept = db.scalars(select(Department).where(Department.kind == "contratistas")).one()
    db.add(UserDepartment(user_id=org["plain"].id, department_id=dept.id, role="jefe"))
    db.commit()
    assert alerts._summaries(db, TODAY, set()) == 0
    kinds = {n.kind for n in db.scalars(select(Notification))}
    assert not kinds & {"resumen_departamento", "resumen_planta"}
    evo = login_as(org["coord"]).get("/api/v1/tablero/evolucion")
    assert evo.status_code == 200
    assert "CONTR" not in evo.text


def test_gerencia_without_flag_gets_404_for_the_department_dashboard(db, org, login_as):
    _configure(login_as, org)
    dept_id = db.scalar(select(Department.id).where(Department.kind == "contratistas"))
    ger = login_as(org["gerencia"])
    assert ger.get(f"/api/v1/tablero?departamento_id={dept_id}").status_code == 404
    assert all(d["codigo"] != "CONTR" for d in ger.get("/api/v1/departments").json())

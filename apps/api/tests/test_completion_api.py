"""Cumplimiento marcado por el aprobador, sin evidencias (decisión del cliente, 2026-11-28): servicio y API.

Por defecto `EVIDENCIAS_HABILITADAS=false`: el aprobador marca la acción como cumplida (fecha de cumplimiento y nota
opcional), las evidencias no se ofrecen y sus endpoints responden 404/409 (reglas-negocio §2.2, §2.4 y §3).
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.domain.condition import Status
from app.models import Action, AuditLog, Evidence, Notification
from tests import factories as f

AS_OF = f.AS_OF
PLAN_START = AS_OF - timedelta(days=40)

pytestmark = pytest.mark.usefixtures("evidences_off")


@pytest.fixture
def org(db, fixed_today):
    fixed_today(AS_OF)
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    plan = f.plan(db, sso)
    plan.start_date = PLAN_START
    db.commit()
    return {
        "sso": sso,
        "plan": plan,
        "admin_sso": f.user(db, "admin", {sso: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "consulta": f.user(db, memberships={sso: "consulta"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


def _action(db, org, status=Status.EN_PROGRESO, responsible="resp", due=AS_OF) -> Action:
    a = f.action(db, org["sso"], org[responsible] if responsible else None, status, plan=org["plan"])
    a.due_date = a.original_due_date = due
    db.commit()
    return a


def _url(a: Action) -> str:
    return f"/api/v1/actions/{a.id}/transicion"


def _done(client, a, **body):
    return client.post(_url(a), json={"destino": "completada", **body})


def _audit(db, event="transition") -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == "action", AuditLog.event == event)))


# ---------- marcar cumplida ----------


@pytest.mark.parametrize("status", [Status.PENDIENTE, Status.EN_PROGRESO])
def test_coordinator_marks_done_with_today_by_default(db, org, login_as, status):
    a = _action(db, org, status)
    a.progress_pct = 40
    db.commit()
    r = _done(login_as(org["coord"]), a)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["estado"] == "completada"
    assert body["avance"] == 100
    assert body["fecha_cierre"] == AS_OF.isoformat()
    assert body["condicion"] == "cumplida"
    assert body["nota_cumplimiento"] is None
    (log,) = _audit(db)
    assert log.diff["status"] == [status.value, "completada"]
    assert log.diff["completed_at"] == [None, AS_OF.isoformat()]
    assert log.diff["progress_pct"] == [40, 100]


def test_mark_done_with_date_and_note(db, org, login_as):
    a = _action(db, org, due=AS_OF - timedelta(days=10))
    when = AS_OF - timedelta(days=3)
    r = _done(login_as(org["coord"]), a, fecha_cumplimiento=when.isoformat(), nota="  Confirmado por correo  ")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["fecha_cierre"] == when.isoformat()
    assert body["condicion"] == "cumplida_tarde"  # la fecha de cumplimiento cuenta, no la del clic
    assert body["nota_cumplimiento"] == "Confirmado por correo"
    (log,) = _audit(db)
    assert log.diff["completion_note"] == [None, "Confirmado por correo"]
    db.expire_all()
    assert db.get(Action, a.id).completion_note == "Confirmado por correo"


@pytest.mark.parametrize(
    ("when", "match"),
    [(AS_OF + timedelta(days=1), "futura"), (PLAN_START - timedelta(days=1), "inicio del plan")],
)
def test_completion_date_limits(db, org, login_as, when, match):
    a = _action(db, org)
    r = _done(login_as(org["coord"]), a, fecha_cumplimiento=when.isoformat())
    assert r.status_code == 422
    assert match in r.json()["detail"]
    db.expire_all()
    assert db.get(Action, a.id).status == Status.EN_PROGRESO


def test_completion_date_on_plan_start_is_ok(db, org, login_as):
    a = _action(db, org)
    assert _done(login_as(org["coord"]), a, fecha_cumplimiento=PLAN_START.isoformat()).status_code == 200


def test_note_max_500(db, org, login_as):
    a = _action(db, org)
    coord = login_as(org["coord"])
    assert _done(coord, a, nota="x" * 501).status_code == 422
    assert _done(coord, a, nota="x" * 500).status_code == 200


@pytest.mark.parametrize(("who", "code"), [("jefe", 403), ("resp", 403), ("gerencia", 403), ("admin_sso", 200)])
def test_only_an_approver_marks_done(db, org, login_as, who, code):
    """El admin marca cumplida como un Aprobador (decisión del cliente, 2026-12-05)."""
    a = _action(db, org)
    assert _done(login_as(org[who]), a).status_code == code


def test_nobody_marks_own_action_done(db, org, login_as):
    a = _action(db, org, responsible="coord")
    r = _done(login_as(org["coord"]), a)
    assert r.status_code == 403
    assert "propia" in r.json()["detail"]
    assert _done(login_as(org["coord2"]), a).status_code == 200


def test_completion_fields_only_when_marking_done(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    r = login_as(org["coord"]).post(
        _url(a), json={"destino": "cancelada", "comentario": "Ya no aplica", "fecha_cumplimiento": AS_OF.isoformat()}
    )
    assert r.status_code == 422


def test_cannot_send_to_review(db, org, login_as):
    a = _action(db, org)
    r = login_as(org["resp"]).post(_url(a), json={"destino": "en_revision"})
    assert r.status_code == 422
    assert "desactivadas" in r.json()["detail"]


def test_offered_transitions(db, org, login_as):
    a = _action(db, org)
    r = login_as(org["coord"]).get(f"/api/v1/plans/{org['plan'].id}")
    (got,) = [x for x in r.json()["acciones"] if x["id"] == a.id]
    by_target = {t["destino"]: t for t in got["transiciones_disponibles"]}
    assert set(by_target) == {"completada", "cancelada"}
    assert by_target["completada"]["pide_cumplimiento"] is True
    assert by_target["cancelada"]["pide_cumplimiento"] is False
    r = login_as(org["resp"]).get(f"/api/v1/plans/{org['plan'].id}")
    (got,) = [x for x in r.json()["acciones"] if x["id"] == a.id]
    assert [t["destino"] for t in got["transiciones_disponibles"]] == ["pendiente"]


# ---------- acciones que ya estaban en revisión ----------


def test_mark_done_from_review_approves_pending_evidence_without_notice(db, org, login_as):
    a = _action(db, org, Status.EN_REVISION)
    sent = AS_OF - timedelta(days=2)
    a.submitted_at = sent
    db.commit()
    ev = f.evidence(db, a, org["resp"])
    r = _done(login_as(org["coord"]), a)
    assert r.status_code == 200, r.text
    assert r.json()["fecha_cierre"] == sent.isoformat()  # por defecto, la fecha de envío
    db.expire_all()
    assert db.get(Evidence, ev.id).review_status == "aprobada"
    assert db.scalars(select(Notification).where(Notification.kind == "aprobada")).first() is None


def test_return_from_review_without_notice(db, org, login_as):
    a = _action(db, org, Status.EN_REVISION)
    f.evidence(db, a, org["resp"])
    r = login_as(org["coord"]).post(_url(a), json={"destino": "en_progreso", "comentario": "Falta confirmar"})
    assert r.status_code == 200, r.text
    assert db.scalars(select(Notification).where(Notification.kind == "rechazada")).first() is None


# ---------- reabrir ----------


def test_reopen_needs_coordinator_and_comment_and_clears_completion(db, org, login_as):
    a = _action(db, org)
    coord = login_as(org["coord"])
    assert _done(coord, a, nota="Confirmado").status_code == 200
    assert login_as(org["jefe"]).post(_url(a), json={"destino": "en_progreso", "comentario": "x"}).status_code == 403
    assert coord.post(_url(a), json={"destino": "en_progreso"}).status_code == 422
    r = coord.post(_url(a), json={"destino": "en_progreso", "comentario": "Se reabrió el hallazgo"})
    assert r.status_code == 200, r.text
    assert r.json()["fecha_cierre"] is None
    db.expire_all()
    assert db.get(Action, a.id).completion_note is None
    log = _audit(db)[-1]
    assert log.diff["completion_note"] == ["Confirmado", None]
    assert log.diff["progress_pct"] == [100, 99]  # el 100 % solo en completada
    assert r.json()["avance"] == 99
    assert log.diff["comentario"] == "Se reabrió el hallazgo"


# ---------- avance ----------


def test_progress_up_to_99_and_100_only_by_marking_done(db, org, login_as):
    a = _action(db, org)
    url = f"/api/v1/actions/{a.id}/avance"
    resp = login_as(org["resp"])
    assert resp.patch(url, json={"avance": 99}).status_code == 200
    r = resp.patch(url, json={"avance": 100})
    assert r.status_code == 422
    assert "cumplida" in r.json()["detail"]
    assert login_as(org["coord"]).patch(url, json={"avance": 100}).status_code == 422


# ---------- quién ve la nota (como las evidencias, §2.4) ----------


@pytest.mark.parametrize(
    ("who", "sees"),
    [("coord2", True), ("gerencia", True), ("jefe", True), ("resp", True), ("consulta", False), ("admin_sso", True)],
)
def test_note_visibility(db, org, login_as, who, sees):
    a = _action(db, org)
    assert _done(login_as(org["coord"]), a, nota="Confirmado por correo").status_code == 200
    r = login_as(org[who]).get(f"/api/v1/plans/{org['plan'].id}")
    assert r.status_code == 200
    (got,) = [x for x in r.json()["acciones"] if x["id"] == a.id]
    assert got["nota_cumplimiento"] == ("Confirmado por correo" if sees else None)
    assert got["fecha_cierre"] == AS_OF.isoformat()


# ---------- indicadores ----------


def test_opportunity_uses_completion_date(db, org, login_as):
    on_time = _action(db, org, due=AS_OF - timedelta(days=5))
    late = _action(db, org, due=AS_OF - timedelta(days=5))
    coord = login_as(org["coord"])
    assert _done(coord, on_time, fecha_cumplimiento=(AS_OF - timedelta(days=6)).isoformat()).status_code == 200
    assert _done(coord, late, fecha_cumplimiento=(AS_OF - timedelta(days=1)).isoformat()).status_code == 200
    ind = coord.get(f"/api/v1/plans/{org['plan'].id}").json()["indicadores"]
    assert ind["completadas"] == 2
    assert ind["completadas_a_tiempo"] == 1
    assert ind["oportunidad"] == 0.5
    assert ind["cumplimiento_a_la_fecha"] == 1.0


# ---------- evidencias apagadas ----------


def test_evidence_endpoints_off(db, org, login_as):
    a = _action(db, org)
    ev = f.evidence(db, a, org["resp"])
    resp = login_as(org["resp"])
    up = resp.post(f"/api/v1/actions/{a.id}/evidencias", files={"archivo": ("a.pdf", b"%PDF-1.4\n", "application/pdf")})
    assert up.status_code == 409
    assert "desactivadas" in up.json()["detail"]
    assert resp.get(f"/api/v1/actions/{a.id}/evidencias").status_code == 404
    assert resp.get(f"/api/v1/evidences/{ev.id}/descarga").status_code == 404
    assert resp.delete(f"/api/v1/evidences/{ev.id}").status_code == 409
    assert resp.get("/api/v1/evidences/limites").status_code == 404
    db.expire_all()
    assert db.get(Evidence, ev.id) is not None  # nada se borra


def test_actions_hide_evidence_when_off(db, org, login_as):
    a = _action(db, org)
    f.evidence(db, a, org["resp"])
    (got,) = login_as(org["resp"]).get("/api/v1/actions/mias").json()
    assert got["evidencias"] == []
    assert got["evidencia_subible"] is False


def test_me_reports_feature(db, org, login_as):
    assert login_as(org["resp"]).get("/api/v1/auth/me").json()["funciones"] == {"evidencias": False}


def test_me_reports_feature_on(db, org, login_as, evidences_on):
    assert login_as(org["resp"]).get("/api/v1/auth/me").json()["funciones"] == {"evidencias": True}


# ---------- bordes (revisión de dominio) ----------


def test_completed_on_the_past_due_date_is_on_time(db, org, login_as):
    due = AS_OF - timedelta(days=4)
    a = _action(db, org, due=due)
    r = _done(login_as(org["coord"]), a, fecha_cumplimiento=due.isoformat())
    assert r.json()["condicion"] == "cumplida"


def test_from_review_without_sent_date_uses_today(db, org, login_as):
    a = _action(db, org, Status.EN_REVISION)  # importada: sin fecha de envío
    r = _done(login_as(org["coord"]), a)
    assert r.json()["fecha_cierre"] == AS_OF.isoformat()


def test_from_review_with_explicit_date(db, org, login_as):
    a = _action(db, org, Status.EN_REVISION)
    a.submitted_at = AS_OF - timedelta(days=2)
    db.commit()
    when = AS_OF - timedelta(days=5)
    assert _done(login_as(org["coord"]), a, fecha_cumplimiento=when.isoformat()).json()["fecha_cierre"] == (
        when.isoformat()
    )


def test_from_review_sent_before_plan_start_falls_back_to_today(db, org, login_as):
    a = _action(db, org, Status.EN_REVISION)
    a.submitted_at = PLAN_START - timedelta(days=1)  # el inicio del plan se movió después
    db.commit()
    r = _done(login_as(org["coord"]), a)
    assert r.status_code == 200, r.text
    assert r.json()["fecha_cierre"] == AS_OF.isoformat()


def test_note_is_checked_after_permission(db, org, login_as):
    a = _action(db, org)
    assert _done(login_as(org["resp_rh"]), a, nota="x" * 400).status_code == 404  # no la ve


def test_reopen_and_mark_again_replaces_date_and_note(db, org, login_as):
    a = _action(db, org)
    coord = login_as(org["coord"])
    first = AS_OF - timedelta(days=3)
    assert _done(coord, a, fecha_cumplimiento=first.isoformat(), nota="Primera").status_code == 200
    assert coord.post(_url(a), json={"destino": "en_progreso", "comentario": "Reabierta"}).status_code == 200
    r = _done(coord, a, nota="Segunda")
    assert r.json()["fecha_cierre"] == AS_OF.isoformat()
    assert r.json()["nota_cumplimiento"] == "Segunda"
    log = _audit(db)[-1]
    assert log.diff["completion_note"] == [None, "Segunda"]
    assert log.diff["completed_at"] == [None, AS_OF.isoformat()]


# ---------- con las evidencias encendidas, el flujo anterior queda igual ----------


def test_with_evidences_on_progress_reaches_100_and_reopen_keeps_it(db, org, login_as, evidences_on):
    a = _action(db, org)
    resp = login_as(org["resp"])
    assert resp.patch(f"/api/v1/actions/{a.id}/avance", json={"avance": 100}).status_code == 200
    a.status = Status.COMPLETADA
    a.completed_at = AS_OF
    db.commit()
    r = login_as(org["coord"]).post(_url(a), json={"destino": "en_progreso", "comentario": "Reabierta"})
    assert r.status_code == 200, r.text
    assert r.json()["avance"] == 100
    assert "progress_pct" not in _audit(db)[-1].diff


def test_with_evidences_on_there_is_no_mark_done(db, org, login_as, evidences_on):
    a = _action(db, org)
    r = _done(login_as(org["coord"]), a)
    assert r.status_code == 422
    assert "aprobar su evidencia" in r.json()["detail"]

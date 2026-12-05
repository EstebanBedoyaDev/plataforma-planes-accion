"""Transiciones de estado de la acción (docs/reglas-negocio.md §2.2, §2.3 y §3): servicio y API."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.domain.condition import ActionDates, Condition, Status, compute_condition
from app.models import Action, AuditLog, Comment, Evidence
from app.services import actions as svc
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from tests import factories as f

# Flujo anterior (reglas-negocio §2.4): evidencias encendidas. El de cumplimiento directo: test_completion_api.py.
pytestmark = pytest.mark.usefixtures("evidences_on")


AS_OF = f.AS_OF
LATER = AS_OF + timedelta(days=9)


@pytest.fixture
def org(db):
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    return {
        "rh": rh,
        "sso": sso,
        "plan": f.plan(db, sso),
        "admin": f.user(db, "admin"),
        "admin_sso": f.user(db, "admin", {sso: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp2": f.user(db, memberships={sso: "responsable"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


def _action(db, org, status=Status.PENDIENTE, responsible="resp", *, submitted_at=None, completed_at=None):
    a = f.action(db, org["sso"], org[responsible] if responsible else None, status, plan=org["plan"])
    a.submitted_at, a.completed_at = submitted_at, completed_at
    db.commit()
    return a


def _go(db, org, who, action, target, comment=None, today=AS_OF):
    return svc.transition(db, org[who], action.id, target, comment=comment, today=today)


def _audit(db, entity: str, event: str) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == entity, AuditLog.event == event)))


def _evidence(db, ev_id: int) -> Evidence:
    db.expire_all()
    return db.get(Evidence, ev_id)


# ---------- responsable: transiciones no reservadas ----------


def test_responsible_moves_forward_and_back(db, org):
    a = _action(db, org)
    _go(db, org, "resp", a, Status.EN_PROGRESO)
    assert a.status == Status.EN_PROGRESO
    _go(db, org, "resp", a, Status.PENDIENTE)  # el responsable puede devolverla
    assert a.status == Status.PENDIENTE
    logs = _audit(db, "action", "transition")
    assert [log.diff["status"] for log in logs] == [["pendiente", "en_progreso"], ["en_progreso", "pendiente"]]
    assert all(log.user_id == org["resp"].id for log in logs)


@pytest.mark.parametrize("who", ["resp2", "coord", "jefe", "admin_sso", "gerencia"])
def test_only_current_responsible_moves_forward(db, org, who):
    a = _action(db, org)
    with pytest.raises(Forbidden):
        _go(db, org, who, a, Status.EN_PROGRESO)
    db.expire_all()
    assert db.get(Action, a.id).status == Status.PENDIENTE
    assert _audit(db, "action", "transition") == []


def test_action_without_responsible_cannot_move_forward(db, org):
    a = _action(db, org, responsible=None)
    with pytest.raises(Conflict, match="responsable"):
        _go(db, org, "coord", a, Status.EN_PROGRESO)


def test_submit_sets_submitted_at_and_requires_pending_evidence(db, org):
    a = _action(db, org, Status.EN_PROGRESO)
    with pytest.raises(Invalid, match="evidencia"):
        _go(db, org, "resp", a, Status.EN_REVISION)
    f.evidence(db, a, org["resp"], review_status="rechazada")  # una rechazada no cuenta
    with pytest.raises(Invalid, match="evidencia"):
        _go(db, org, "resp", a, Status.EN_REVISION)
    f.evidence(db, a, org["resp"])
    _go(db, org, "resp", a, Status.EN_REVISION)
    assert (a.status, a.submitted_at) == (Status.EN_REVISION, AS_OF)
    assert _audit(db, "action", "transition")[0].diff["submitted_at"] == [None, AS_OF.isoformat()]


# ---------- aprobar ----------


def _in_review(db, org, responsible="resp", uploader="resp"):
    a = _action(db, org, Status.EN_REVISION, responsible, submitted_at=AS_OF)
    ev = f.evidence(db, a, org[uploader])
    return a, ev


def test_approve_uses_submitted_at_and_approves_pending_evidence(db, org):
    a, ev = _in_review(db, org)
    old = f.evidence(db, a, org["resp"], review_status="rechazada")
    _go(db, org, "coord", a, Status.COMPLETADA, today=LATER)  # el revisor tarda 9 días: no penaliza
    assert (a.status, a.completed_at, a.submitted_at) == (Status.COMPLETADA, AS_OF, AS_OF)
    ev = _evidence(db, ev.id)
    assert (ev.review_status, ev.reviewed_by) == ("aprobada", org["coord"].id)
    assert ev.reviewed_at is not None
    assert _evidence(db, old.id).review_status == "rechazada"  # las de ciclos anteriores no cambian
    log = _audit(db, "action", "transition")[0]
    assert log.diff["status"] == ["en_revision", "completada"]
    assert log.diff["completed_at"] == [None, AS_OF.isoformat()]
    ev_logs = _audit(db, "evidence", "review")
    assert [(e.entity_id, e.diff["review_status"]) for e in ev_logs] == [(ev.id, ["pendiente", "aprobada"])]


def test_approve_with_null_submitted_at_uses_today(db, org):
    a = _action(db, org, Status.EN_REVISION)  # importada ya en revisión, sin fecha de envío
    f.evidence(db, a, org["resp"])
    _go(db, org, "coord", a, Status.COMPLETADA, today=LATER)
    assert a.completed_at == LATER


def test_optional_comment_on_approval_is_saved(db, org):
    a, _ = _in_review(db, org)
    _go(db, org, "coord", a, Status.COMPLETADA, comment="  Buen trabajo  ")
    c = db.scalars(select(Comment)).one()
    assert (c.action_id, c.user_id, c.body) == (a.id, org["coord"].id, "Buen trabajo")
    log = _audit(db, "action", "transition")[0]
    assert (log.diff["comentario"], log.diff["comment_id"]) == ("Buen trabajo", c.id)


@pytest.mark.parametrize("who", ["gerencia", "jefe", "resp2"])
def test_only_approvers_approve(db, org, who):
    a, ev = _in_review(db, org)
    with pytest.raises((Forbidden, NotFound)):
        _go(db, org, who, a, Status.COMPLETADA)
    db.expire_all()
    assert db.get(Action, a.id).status == Status.EN_REVISION
    assert _evidence(db, ev.id).review_status == "pendiente"


@pytest.mark.parametrize("who", ["admin", "admin_sso"])
def test_admin_approves_like_an_approver_with_or_without_membership(db, org, who):
    """Acceso total (decisión del cliente, 2026-12-05)."""
    a, ev = _in_review(db, org)
    _go(db, org, who, a, Status.COMPLETADA)
    assert a.status == Status.COMPLETADA
    assert _evidence(db, ev.id).review_status == "aprobada"


def test_admin_who_uploaded_evidence_does_not_review(db, org):
    a, _ = _in_review(db, org)
    f.evidence(db, a, org["admin"], review_status="rechazada")  # p. ej. de antes, cuando el admin pudo subir
    with pytest.raises(Forbidden, match="subió evidencia"):
        _go(db, org, "admin", a, Status.COMPLETADA)


def test_coordinator_does_not_approve_own_action(db, org):
    a, _ = _in_review(db, org, responsible="coord", uploader="coord")
    with pytest.raises(Forbidden, match="propia"):
        _go(db, org, "coord", a, Status.COMPLETADA)
    _go(db, org, "coord2", a, Status.COMPLETADA)  # la gestiona el otro coordinador
    assert a.status == Status.COMPLETADA


@pytest.mark.parametrize("review_status", ["pendiente", "rechazada", "aprobada"])
def test_coordinator_who_uploaded_any_evidence_does_not_review(db, org, review_status):
    a, _ = _in_review(db, org)
    f.evidence(db, a, org["coord"], review_status=review_status)
    with pytest.raises(Forbidden, match="subió evidencia"):
        _go(db, org, "coord", a, Status.COMPLETADA)
    with pytest.raises(Forbidden, match="subió evidencia"):
        _go(db, org, "coord", a, Status.EN_PROGRESO, comment="No sirve")


# ---------- rechazar ----------


def test_reject_requires_comment(db, org):
    a, ev = _in_review(db, org)
    for comment in (None, "", "   "):
        with pytest.raises(Invalid, match="comentario"):
            _go(db, org, "coord", a, Status.EN_PROGRESO, comment=comment)
    assert _evidence(db, ev.id).review_status == "pendiente"
    assert db.scalars(select(Comment)).all() == []


def test_reject_marks_evidence_and_clears_submitted_at(db, org):
    a, ev = _in_review(db, org)
    _go(db, org, "coord", a, Status.EN_PROGRESO, comment="Falta la firma del jefe")
    assert (a.status, a.submitted_at, a.completed_at) == (Status.EN_PROGRESO, None, None)
    ev = _evidence(db, ev.id)
    assert (ev.review_status, ev.review_comment, ev.reviewed_by) == (
        "rechazada",
        "Falta la firma del jefe",
        org["coord"].id,
    )
    assert ev.reviewed_at is not None
    c = db.scalars(select(Comment)).one()
    assert (c.body, c.user_id) == ("Falta la firma del jefe", org["coord"].id)
    log = _audit(db, "action", "transition")[0]
    assert log.diff["status"] == ["en_revision", "en_progreso"]
    assert log.diff["submitted_at"] == [AS_OF.isoformat(), None]
    assert (log.diff["comentario"], log.diff["comment_id"]) == ("Falta la firma del jefe", c.id)
    ev_log = _audit(db, "evidence", "review")[0]
    assert ev_log.diff["review_status"] == ["pendiente", "rechazada"]
    assert ev_log.diff["review_comment"] == [None, "Falta la firma del jefe"]


# ---------- fechas: a tiempo o tarde (§3) ----------


def _condition(a: Action) -> Condition:
    dates = ActionDates(a.status, a.start_date, a.due_date, completed_at=a.completed_at, submitted_at=a.submitted_at)
    return compute_condition(dates, LATER)


@pytest.mark.parametrize(
    ("sent", "expected"), [(AS_OF, Condition.CUMPLIDA), (AS_OF + timedelta(days=1), Condition.CUMPLIDA_TARDE)]
)
def test_sent_on_due_date_is_on_time_even_if_approved_later(db, org, sent, expected):
    a = _action(db, org, Status.EN_PROGRESO)  # due_date = AS_OF
    f.evidence(db, a, org["resp"])
    _go(db, org, "resp", a, Status.EN_REVISION, today=sent)
    _go(db, org, "coord", a, Status.COMPLETADA, today=LATER)
    assert a.completed_at == sent
    assert _condition(a) == expected


def test_resubmission_after_reject_counts_second_date(db, org):
    a = _action(db, org, Status.EN_PROGRESO)
    f.evidence(db, a, org["resp"])
    _go(db, org, "resp", a, Status.EN_REVISION, today=AS_OF - timedelta(days=5))
    _go(db, org, "coord", a, Status.EN_PROGRESO, comment="Falta la firma")
    f.evidence(db, a, org["resp"])
    second = AS_OF + timedelta(days=2)
    _go(db, org, "resp", a, Status.EN_REVISION, today=second)
    _go(db, org, "coord", a, Status.COMPLETADA, today=LATER)
    assert a.completed_at == second
    assert _condition(a) == Condition.CUMPLIDA_TARDE


def test_resubmission_after_reopen_counts_new_date(db, org):
    a = _action(
        db, org, Status.COMPLETADA, submitted_at=AS_OF - timedelta(days=5), completed_at=AS_OF - timedelta(days=5)
    )
    _go(db, org, "coord", a, Status.EN_PROGRESO, comment="Falta un registro")
    f.evidence(db, a, org["resp"])
    _go(db, org, "resp", a, Status.EN_REVISION, today=AS_OF)
    _go(db, org, "coord", a, Status.COMPLETADA, today=LATER)
    assert (a.submitted_at, a.completed_at) == (AS_OF, AS_OF)
    assert _condition(a) == Condition.CUMPLIDA


# ---------- reabrir, cancelar, reactivar ----------


def test_reopen_clears_dates(db, org):
    a = _action(db, org, Status.COMPLETADA, submitted_at=AS_OF, completed_at=AS_OF)
    with pytest.raises(Invalid, match="comentario"):
        _go(db, org, "coord", a, Status.EN_PROGRESO)
    _go(db, org, "coord", a, Status.EN_PROGRESO, comment="La auditoría pidió otro registro")
    assert (a.status, a.submitted_at, a.completed_at) == (Status.EN_PROGRESO, None, None)
    log = _audit(db, "action", "transition")[0]
    assert log.diff["completed_at"] == [AS_OF.isoformat(), None]
    assert log.diff["submitted_at"] == [AS_OF.isoformat(), None]


def test_responsible_does_not_reopen_or_cancel_own(db, org):
    a = _action(db, org, Status.COMPLETADA, submitted_at=AS_OF, completed_at=AS_OF)
    with pytest.raises(Forbidden):
        _go(db, org, "resp", a, Status.EN_PROGRESO, comment="Quiero corregir")
    b = _action(db, org)
    with pytest.raises(Forbidden):
        _go(db, org, "resp", b, Status.CANCELADA, comment="Ya no aplica")


@pytest.mark.parametrize("who", ["jefe", "gerencia", "resp2"])
@pytest.mark.parametrize(
    ("status", "target"),
    [
        (Status.PENDIENTE, Status.CANCELADA),
        (Status.CANCELADA, Status.PENDIENTE),
        (Status.COMPLETADA, Status.EN_PROGRESO),
    ],
)
def test_only_approvers_cancel_reopen_reactivate(db, org, who, status, target):
    a = _action(db, org, status)
    with pytest.raises(Forbidden):
        _go(db, org, who, a, target, comment="Motivo")
    _go(db, org, "admin", a, target, comment="Motivo")  # el admin, como un aprobador (2026-12-05)
    assert a.status == target


@pytest.mark.parametrize(
    ("status", "target"),
    [
        (Status.PENDIENTE, Status.CANCELADA),
        (Status.CANCELADA, Status.PENDIENTE),
        (Status.COMPLETADA, Status.EN_PROGRESO),
    ],
)
def test_coordinator_does_not_cancel_reopen_reactivate_own(db, org, status, target):
    a = _action(db, org, status, responsible="coord")
    with pytest.raises(Forbidden, match="propia"):
        _go(db, org, "coord", a, target, comment="Motivo")
    _go(db, org, "coord2", a, target, comment="Motivo")
    assert a.status == target


def test_cancel_and_reactivate_keep_dates(db, org):
    a = _action(db, org, Status.EN_PROGRESO)
    with pytest.raises(Invalid, match="comentario"):
        _go(db, org, "coord", a, Status.CANCELADA)
    _go(db, org, "coord", a, Status.CANCELADA, comment="Ya no aplica")
    assert a.status == Status.CANCELADA
    _go(db, org, "coord", a, Status.PENDIENTE, comment="Vuelve a aplicar")
    assert (a.status, a.submitted_at, a.completed_at) == (Status.PENDIENTE, None, None)
    assert [c.body for c in db.scalars(select(Comment).order_by(Comment.id))] == ["Ya no aplica", "Vuelve a aplicar"]
    logs = _audit(db, "action", "transition")
    assert all("submitted_at" not in log.diff and "completed_at" not in log.diff for log in logs)


def test_cancel_in_review_rejects_pending_evidence(db, org):
    a, ev = _in_review(db, org)
    _go(db, org, "coord", a, Status.CANCELADA, comment="Hallazgo anulado")
    assert (a.status, a.submitted_at) == (Status.CANCELADA, None)
    ev = _evidence(db, ev.id)
    assert (ev.review_status, ev.review_comment, ev.reviewed_by) == (
        "rechazada",
        "Acción cancelada: Hallazgo anulado",
        org["coord"].id,
    )
    assert [e.diff["review_status"] for e in _audit(db, "evidence", "review")] == [["pendiente", "rechazada"]]
    _go(db, org, "coord", a, Status.PENDIENTE, comment="Vuelve a aplicar")
    with pytest.raises(Invalid, match="evidencia"):  # la evidencia vieja ya no cuenta como pendiente
        _go(db, org, "resp", a, Status.EN_REVISION)


def test_invalid_transition_is_invalid(db, org):
    a = _action(db, org)
    with pytest.raises(Invalid, match="aprobar su evidencia"):  # con evidencias, no se completa directo
        _go(db, org, "coord", a, Status.COMPLETADA)
    with pytest.raises(Invalid, match="no permitida"):
        _go(db, org, "resp", a, Status.PENDIENTE)


# ---------- plan y visibilidad ----------


@pytest.mark.parametrize("plan_status", ["borrador", "cerrado"])
def test_plan_not_active_is_conflict(db, org, plan_status):
    a = _action(db, org)
    org["plan"].status = plan_status
    db.commit()
    with pytest.raises(Conflict, match="plan"):
        _go(db, org, "resp", a, Status.EN_PROGRESO)
    with pytest.raises(Conflict, match="plan"):
        _go(db, org, "coord", a, Status.CANCELADA, comment="Ya no aplica")


def test_not_visible_is_not_found(db, org):
    a = _action(db, org)
    with pytest.raises(NotFound):
        _go(db, org, "resp_rh", a, Status.EN_PROGRESO)
    with pytest.raises(NotFound):
        svc.transition(db, org["coord"], 999_999, Status.EN_PROGRESO, comment=None, today=AS_OF)


# ---------- API ----------


def _url(a: Action) -> str:
    return f"/api/v1/actions/{a.id}/transicion"


def test_api_flow_submit_approve(db, org, login_as, fixed_today):
    fixed_today(AS_OF)
    a = _action(db, org, Status.EN_PROGRESO)
    f.evidence(db, a, org["resp"])
    r = login_as(org["resp"]).post(_url(a), json={"destino": "en_revision"})
    assert r.status_code == 200, r.text
    assert (r.json()["estado"], r.json()["fecha_envio"]) == ("en_revision", AS_OF.isoformat())
    fixed_today(LATER)
    r = login_as(org["coord"]).post(_url(a), json={"destino": "completada", "comentario": "Conforme"})
    assert r.status_code == 200, r.text
    assert (r.json()["estado"], r.json()["fecha_cierre"]) == ("completada", AS_OF.isoformat())


def test_api_errors(db, org, login_as):
    a = _action(db, org)
    other = login_as(org["resp2"])
    assert other.post(_url(a), json={"destino": "en_progreso"}).status_code == 403

    coord = login_as(org["coord"])
    r = coord.post(_url(a), json={"destino": "completada"})
    assert r.status_code == 422
    assert r.json() == {"detail": "La acción se completa al aprobar su evidencia: primero se envía a revisión"}

    r = coord.post(_url(a), json={"destino": "archivada"})
    assert r.status_code == 422 and r.json()["mensaje"] == "Datos no válidos"
    assert "archivada" not in r.text  # nunca se devuelve el valor recibido

    r = coord.post(_url(a), json={"destino": "cancelada"})
    assert r.status_code == 422 and "comentario" in r.json()["detail"]

    org["plan"].status = "cerrado"
    db.commit()
    r = coord.post(_url(a), json={"destino": "cancelada", "comentario": "Ya no aplica"})
    assert r.status_code == 409 and "plan" in r.json()["detail"]

    assert login_as(org["resp_rh"]).post(_url(a), json={"destino": "en_progreso"}).status_code == 404


def test_api_admin_approves(db, org, login_as):
    a, _ = _in_review(db, org)
    r = login_as(org["admin"]).post(_url(a), json={"destino": "completada"})
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "completada"


# ---------- cancelar con evidencia pendiente y responsable al reactivar ----------


def test_cancel_outside_review_rejects_pending_evidence(db, org):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = f.evidence(db, a, org["resp"])  # subida, aún sin enviar
    _go(db, org, "coord", a, Status.CANCELADA, comment="Ya no aplica")
    ev = _evidence(db, ev.id)
    assert (ev.review_status, ev.review_comment) == ("rechazada", "Acción cancelada: Ya no aplica")
    assert "submitted_at" not in _audit(db, "action", "transition")[0].diff


def test_uploader_cannot_cancel_with_pending_evidence(db, org):
    a = _action(db, org, Status.EN_PROGRESO)
    f.evidence(db, a, org["coord"])
    with pytest.raises(Forbidden, match="subió evidencia"):
        _go(db, org, "coord", a, Status.CANCELADA, comment="Ya no aplica")
    b = _action(db, org, Status.EN_PROGRESO)
    f.evidence(db, b, org["coord"], review_status="rechazada")  # sin pendientes: cancelar no rechaza nada
    _go(db, org, "coord", b, Status.CANCELADA, comment="Ya no aplica")
    assert b.status == Status.CANCELADA


@pytest.mark.parametrize(
    ("status", "target"), [(Status.CANCELADA, Status.PENDIENTE), (Status.COMPLETADA, Status.EN_PROGRESO)]
)
@pytest.mark.parametrize("change", ["inactive", "no_membership", "admin"])
def test_revive_drops_responsible_no_longer_valid(db, org, status, target, change):
    a = _action(db, org, status)
    resp = org["resp"]
    if change == "inactive":
        resp.active = False
    elif change == "admin":
        resp.global_role = "admin"
    else:
        for m in list(resp.memberships):
            db.delete(m)
    db.commit()
    _go(db, org, "coord", a, target, comment="Vuelve a aplicar")
    assert (a.status, a.responsible_id) == (target, None)
    assert _audit(db, "action", "transition")[0].diff["responsible_id"] == [resp.id, None]


def test_revive_keeps_valid_responsible(db, org):
    a = _action(db, org, Status.CANCELADA)
    _go(db, org, "coord", a, Status.PENDIENTE, comment="Vuelve a aplicar")
    assert a.responsible_id == org["resp"].id
    assert "responsible_id" not in _audit(db, "action", "transition")[0].diff

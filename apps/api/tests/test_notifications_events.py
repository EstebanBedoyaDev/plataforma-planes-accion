"""Avisos de eventos (reglas-negocio §5.1.2): nacen en la transacción del cambio; destinatarios correctos."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.domain.condition import Status
from app.models import AuditLog, Notification
from app.services import actions as svc
from app.services import plans as plans_svc
from tests import factories as f

# Flujo anterior (reglas-negocio §2.4): evidencias encendidas. El de cumplimiento directo: test_completion_api.py.
pytestmark = pytest.mark.usefixtures("evidences_on")


AS_OF = f.AS_OF


def _notes(db, kind: str | None = None) -> list[Notification]:
    db.expire_all()
    q = select(Notification).order_by(Notification.id)
    if kind:
        q = q.where(Notification.kind == kind)
    return list(db.scalars(q))


def _recipients(db, kind: str) -> set[int]:
    return {n.user_id for n in _notes(db, kind)}


@pytest.fixture
def org(db):
    sso = f.dept(db, "SSO")
    org = {
        "sso": sso,
        "plan": f.plan(db, sso),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "coord3": f.user(db, "coordinador_planta"),
        "coord_inactivo": f.user(db, "coordinador_planta", active=False),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp2": f.user(db, memberships={sso: "responsable"}),
    }
    return org


def _create(db, org, actor="coord", responsible="resp", plan=None):
    return svc.create(
        db,
        org[actor],
        (plan or org["plan"]).id,
        today=AS_OF,
        action_text="Texto",
        due_date=AS_OF + timedelta(days=30),
        responsible_id=org[responsible].id if responsible else None,
    )


# ---------- asignada ----------


def test_create_notifies_new_responsible_in_same_transaction(db, org):
    action = _create(db, org)
    [n] = _notes(db)
    assert (n.user_id, n.kind, n.action_id, n.plan_id) == (org["resp"].id, "asignada", action.id, org["plan"].id)
    assert n.email_status == "pendiente" and n.read_at is None and n.for_date is None
    log = db.scalar(select(AuditLog).where(AuditLog.entity == "action", AuditLog.event == "create"))
    assert n.dedupe_key == f"asignada:u{org['resp'].id}:r{action.id}:l{log.id}"


def test_jefe_creating_also_notifies(db, org):
    _create(db, org, actor="jefe")
    assert _recipients(db, "asignada") == {org["resp"].id}


def test_without_responsible_nothing(db, org):
    _create(db, org, responsible=None)
    assert _notes(db) == []


def test_draft_plan_does_not_notify(db, org):
    draft = f.plan(db, org["sso"], status="borrador")
    _create(db, org, plan=draft)
    assert _notes(db) == []


def test_reassign_notifies_new_responsible_and_back_again(db, org):
    action = _create(db, org)
    svc.update(db, org["coord"], action.id, {"responsible_id": org["resp2"].id})
    svc.update(db, org["coord"], action.id, {"responsible_id": org["resp"].id})
    assert [n.user_id for n in _notes(db, "asignada")] == [org["resp"].id, org["resp2"].id, org["resp"].id]


def test_coordinator_as_responsible_is_notified_by_another_coordinator(db, org):
    _create(db, org, actor="coord", responsible="coord2")
    assert _recipients(db, "asignada") == {org["coord2"].id}


@pytest.mark.parametrize("change", ["inactivo", "sin_correo", "invitacion"])
def test_recipient_who_cannot_receive_gets_nothing(db, org, change):
    resp = org["resp"]
    if change == "sin_correo":
        resp.email = None
    elif change == "invitacion":
        resp.password_hash = None
    db.commit()
    if change == "inactivo":
        # Un inactivo no puede ser responsable nuevo: se desactiva después de asignarlo, antes de reasignar la fecha.
        action = _create(db, org)
        resp.active = False
        db.commit()
        svc.update(db, org["coord"], action.id, {"due_date": action.due_date + timedelta(days=5)}, reason="Motivo")
        assert _notes(db, "fecha_cambiada") == []
    else:
        _create(db, org)
        assert _notes(db) == []


# ---------- fecha límite cambiada ----------


def test_due_date_change_notifies_responsible(db, org):
    action = _create(db, org)
    svc.update(db, org["coord"], action.id, {"due_date": action.due_date + timedelta(days=7)}, reason="Pedido")
    assert _recipients(db, "fecha_cambiada") == {org["resp"].id}


def test_other_edits_do_not_notify(db, org):
    action = _create(db, org)
    svc.update(db, org["coord"], action.id, {"priority": "alta"})
    assert len(_notes(db)) == 1  # solo la asignación inicial


def test_reassign_and_due_change_together_only_assigned(db, org):
    action = _create(db, org)
    svc.update(
        db,
        org["coord"],
        action.id,
        {"responsible_id": org["resp2"].id, "due_date": action.due_date + timedelta(days=3)},
        reason="Motivo",
    )
    assert _recipients(db, "asignada") == {org["resp"].id, org["resp2"].id}
    assert _notes(db, "fecha_cambiada") == []


# ---------- por revisar, aprobada y rechazada ----------


def _to_review(db, org, *, extra_uploader=None):
    action = f.action(db, org["sso"], org["resp"], plan=org["plan"])
    f.evidence(db, action, org["resp"])
    if extra_uploader is not None:
        f.evidence(db, action, org[extra_uploader], review_status="rechazada")
    svc.transition(db, org["resp"], action.id, Status.EN_REVISION, comment=None, today=AS_OF)
    return action


def test_review_requested_goes_to_active_approvers_only(db, org):
    _to_review(db, org)
    assert _recipients(db, "por_revisar") == {org["coord"].id, org["coord2"].id, org["coord3"].id}


def test_review_requested_never_goes_to_the_admin(db, org):
    """El admin aprueba como un Aprobador (2026-12-05), pero no recibe avisos: es la cuenta de soporte."""
    admin = f.user(db, "admin")
    admin_sso = f.user(db, "admin", {org["sso"]: "jefe"})
    _to_review(db, org)
    assert not _recipients(db, "por_revisar") & {admin.id, admin_sso.id}


def test_review_requested_excludes_responsible_approver(db, org):
    action = f.action(db, org["sso"], org["coord2"], plan=org["plan"])
    f.evidence(db, action, org["coord2"])
    svc.transition(db, org["coord2"], action.id, Status.EN_REVISION, comment=None, today=AS_OF)
    assert _recipients(db, "por_revisar") == {org["coord"].id, org["coord3"].id}


def test_review_requested_excludes_approver_who_uploaded_evidence(db, org):
    """Quien subió cualquier evidencia de la acción (también una rechazada) no puede aprobarla: no se le avisa."""
    _to_review(db, org, extra_uploader="coord3")
    assert _recipients(db, "por_revisar") == {org["coord"].id, org["coord2"].id}


def test_approved_and_rejected_notify_responsible(db, org):
    action = _to_review(db, org)
    svc.transition(db, org["coord"], action.id, Status.EN_PROGRESO, comment="Falta firma", today=AS_OF)
    assert _recipients(db, "rechazada") == {org["resp"].id}
    f.evidence(db, action, org["resp"])
    svc.transition(db, org["resp"], action.id, Status.EN_REVISION, comment=None, today=AS_OF)
    svc.transition(db, org["coord"], action.id, Status.COMPLETADA, comment=None, today=AS_OF)
    assert _recipients(db, "aprobada") == {org["resp"].id}
    # Nunca a quien hizo el cambio, nunca el comentario en el aviso.
    assert all(n.user_id != org["coord"].id for n in _notes(db) if n.kind in ("aprobada", "rechazada"))
    assert all("Falta firma" not in str(n.data) for n in _notes(db))


def test_other_transitions_do_not_notify(db, org):
    action = f.action(db, org["sso"], org["resp"], plan=org["plan"])
    svc.transition(db, org["resp"], action.id, Status.EN_PROGRESO, comment=None, today=AS_OF)
    svc.transition(db, org["coord"], action.id, Status.CANCELADA, comment="Ya no aplica", today=AS_OF)
    assert _notes(db) == []


# ---------- plan que pasa a activo ----------


def test_plan_activation_sends_one_notice_per_responsible(db, org):
    draft = f.plan(db, org["sso"], status="borrador")
    a1 = f.action(db, org["sso"], org["resp"], plan=draft)
    a2 = f.action(db, org["sso"], org["resp"], plan=draft)
    a3 = f.action(db, org["sso"], org["resp2"], plan=draft)
    f.action(db, org["sso"], org["resp2"], Status.CANCELADA, plan=draft)
    f.action(db, org["sso"], None, plan=draft)
    plans_svc.update(db, org["coord"], draft.id, {"status": "activo"})
    notes = _notes(db, "asignadas_plan")
    assert {n.user_id: n.data["acciones"] for n in notes} == {
        org["resp"].id: [a1.id, a2.id],
        org["resp2"].id: [a3.id],
    }
    assert all(n.plan_id == draft.id and n.action_id is None for n in notes)


def test_reopening_a_closed_plan_does_not_notify(db, org):
    closed = f.plan(db, org["sso"], status="cerrado")
    f.action(db, org["sso"], org["resp"], Status.COMPLETADA, plan=closed)
    plans_svc.update(db, org["coord"], closed.id, {"status": "activo"}, reason="Auditoría")
    assert _notes(db) == []

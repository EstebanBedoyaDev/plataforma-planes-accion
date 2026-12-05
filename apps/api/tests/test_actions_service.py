"""Servicio de acciones: alta con seq y plazo, edición con motivo, responsable válido y avance del responsable."""

from datetime import date

import pytest
from sqlalchemy import select

from app.domain.condition import Status
from app.models import Action, AuditLog
from app.services import actions as svc
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from tests import factories as f

AS_OF = f.AS_OF


def _audit(db, event: str) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == "action", AuditLog.event == event)))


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
        "coord_inactivo": f.user(db, "coordinador_planta", active=False),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "jefe_rh": f.user(db, memberships={rh: "jefe"}),
        "admin_jefe": f.user(db, "admin", {sso: "jefe"}),
        "consulta": f.user(db, memberships={sso: "consulta"}),
        "jefe_inactivo": f.user(db, memberships={sso: "jefe"}, active=False),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp2": f.user(db, memberships={sso: "responsable"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
        "inactivo": f.user(db, memberships={sso: "responsable"}, active=False),
    }


def _create(db, org, who="coord", **kw):
    kw = {"action_text": "Actualizar el procedimiento", "due_date": date(2026, 12, 15), **kw}
    return svc.create(db, org[who], org["plan"].id, today=AS_OF, **kw)


# ---------- alta ----------


def test_create_assigns_seq_and_original_due_date_with_audit(db, org):
    a1 = _create(db, org, responsible_id=org["resp"].id, finding="Falta registro", finding_type="nc_menor")
    a2 = _create(db, org)
    assert (a1.seq, a2.seq) == (1, 2)
    assert a1.original_due_date == a1.due_date == date(2026, 12, 15)
    assert a1.status == Status.PENDIENTE
    log = _audit(db, "create")[0]
    assert (log.entity_id, log.user_id) == (a1.id, org["coord"].id)
    assert log.diff["seq"] == [None, 1]
    assert log.diff["due_date"] == [None, "2026-12-15"]
    assert log.diff["original_due_date"] == [None, "2026-12-15"]
    assert log.diff["responsible_id"] == [None, org["resp"].id]
    assert log.diff["plan_id"] == [None, org["plan"].id]


def test_seq_continues_after_existing_actions(db, org):
    f.action(db, org["sso"], org["resp"], plan=org["plan"])  # seq arbitrario de la fábrica
    existing = db.scalar(select(Action.seq).where(Action.plan_id == org["plan"].id))
    assert _create(db, org).seq == existing + 1


@pytest.mark.parametrize("who", ["gerencia", "resp", "consulta"])
def test_visible_plan_without_create_permission_is_403(db, org, who):
    """Ven el plan pero no crean acciones: solo el aprobador y el jefe del departamento (§2.1)."""
    with pytest.raises(Forbidden):
        _create(db, org, who=who)
    assert db.scalars(select(Action)).all() == []


@pytest.mark.parametrize("who", ["jefe_rh", "resp_rh", "jefe_inactivo"])
def test_plan_not_visible_is_404(db, org, who):
    with pytest.raises(NotFound):
        _create(db, org, who=who)
    assert db.scalars(select(Action)).all() == []


@pytest.mark.parametrize("who", ["admin", "admin_sso", "admin_jefe"])
def test_admin_creates_edits_and_reschedules_like_an_approver(db, org, who):
    """Acceso total (decisión del cliente, 2026-12-05), con o sin membresías; nunca se asigna a sí mismo."""
    a = _create(db, org, who=who, responsible_id=org["resp"].id)
    svc.update(db, org[who], a.id, {"priority": "alta"})
    svc.update(db, org[who], a.id, {"due_date": date(2027, 1, 15)}, reason="Prórroga")
    svc.update_progress(db, org[who], a.id, 40)
    svc.reschedule(db, org[who], org["plan"].id, [a.id], date(2027, 1, 22), reason="Contratista")
    db.expire_all()
    a = db.get(Action, a.id)
    assert (a.priority, a.progress_pct, a.due_date, a.original_due_date) == (
        "alta",
        40,
        date(2027, 1, 22),
        date(2026, 12, 15),
    )
    with pytest.raises((Forbidden, Invalid)):
        svc.update(db, org[who], a.id, {"responsible_id": org[who].id})  # el admin nunca es responsable


def test_permission_is_checked_before_validation(db, org):
    """Quien no puede crear recibe 403/404, no un 422 que revele las reglas de validación."""
    with pytest.raises(Forbidden):
        _create(db, org, who="resp", due_date=None)
    with pytest.raises(NotFound):
        _create(db, org, who="jefe_rh", action_text=" ")


def test_jefe_creates_in_own_department_with_explicit_date(db, org):
    a = _create(db, org, who="jefe", responsible_id=org["resp"].id)
    assert (a.due_date, a.original_due_date, a.responsible_id) == (date(2026, 12, 15),) * 2 + (org["resp"].id,)
    [log] = _audit(db, "create")
    assert (log.entity_id, log.user_id) == (a.id, org["jefe"].id)
    assert log.diff["responsible_id"] == [None, org["resp"].id]


def test_jefe_creates_with_shortcut(db, org):
    kw = {"due_date": None, "months": 2, "start_date": date(2027, 1, 31), "responsible_id": org["resp"].id}
    a = _create(db, org, who="jefe", **kw)
    assert a.due_date == a.original_due_date == date(2027, 3, 31)
    [log] = _audit(db, "create")
    assert (log.user_id, log.diff["plazo_meses"]) == (org["jefe"].id, 2)


def test_jefe_must_assign_responsible(db, org):
    with pytest.raises(Invalid, match="Indica el responsable de la acción"):
        _create(db, org, who="jefe")
    with pytest.raises(Invalid, match="Indica el responsable de la acción"):
        _create(db, org, who="jefe", due_date=None, months=1)
    assert db.scalars(select(Action)).all() == []


def test_coordinator_may_create_without_responsible(db, org):
    assert _create(db, org).responsible_id is None


def test_jefe_may_be_responsible_of_its_own_action(db, org):
    """Decisión del cliente (2026-11-24): el jefe se elige a sí mismo como responsable al crear (§2.1)."""
    a = _create(db, org, who="jefe", responsible_id=org["jefe"].id)
    assert a.responsible_id == org["jefe"].id


def test_jefe_of_other_department_cannot_self_assign(db, org):
    """El jefe de RH no ve el plan de SSO (404): no crea ni se asigna en un departamento ajeno."""
    with pytest.raises(NotFound):
        _create(db, org, who="jefe_rh", responsible_id=org["jefe_rh"].id)
    assert db.scalars(select(Action)).all() == []


@pytest.mark.usefixtures("evidences_on")  # flujo con evidencias
def test_jefe_self_assigned_still_needs_another_approver(db, org):
    """Regla 2: el jefe-responsable envía a revisión; aprueba un aprobador distinto; el jefe no aprueba."""
    a = _create(db, org, who="jefe", responsible_id=org["jefe"].id)
    f.evidence(db, a, org["jefe"])
    svc.transition(db, org["jefe"], a.id, Status.EN_PROGRESO, comment=None, today=AS_OF)
    svc.transition(db, org["jefe"], a.id, Status.EN_REVISION, comment=None, today=AS_OF)
    with pytest.raises(Forbidden):
        svc.transition(db, org["jefe"], a.id, Status.COMPLETADA, comment=None, today=AS_OF)
    svc.transition(db, org["coord"], a.id, Status.COMPLETADA, comment=None, today=AS_OF)
    assert db.get(Action, a.id).status == Status.COMPLETADA


def test_jefe_cannot_edit_the_action_it_created(db, org):
    """El jefe solo crea: textos, prioridad, responsable y fecha límite los cambia el aprobador (§2.1)."""
    a = _create(db, org, who="jefe", responsible_id=org["resp"].id)
    for changes, reason in [
        ({"action_text": "Otro texto"}, None),
        ({"priority": "alta"}, None),
        ({"responsible_id": org["resp2"].id}, None),
        ({"due_date": date(2027, 1, 15)}, "Reprogramación"),
    ]:
        with pytest.raises(Forbidden):
            svc.update(db, org["jefe"], a.id, changes, reason=reason)
    with pytest.raises(Forbidden):
        svc.update_progress(db, org["jefe"], a.id, 50)
    assert _audit(db, "update") == []


def test_jefe_cannot_add_actions_to_closed_plan(db, org):
    closed = f.plan(db, org["sso"], status="cerrado")
    with pytest.raises(Conflict):
        svc.create(
            db, org["jefe"], closed.id, today=AS_OF, action_text="X", due_date=AS_OF, responsible_id=org["resp"].id
        )


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (date(2027, 1, 31), 1, date(2027, 2, 28)),  # fin de mes, no bisiesto
        (date(2028, 1, 31), 1, date(2028, 2, 29)),  # bisiesto
        (date(2026, 3, 31), 1, date(2026, 4, 30)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),
        (None, 2, date(2026, 12, 11)),  # sin start_date: desde hoy en la planta
    ],
)
def test_due_date_shortcut(db, org, start, months, expected):
    a = _create(db, org, due_date=None, months=months, start_date=start)
    assert a.due_date == a.original_due_date == expected


@pytest.mark.parametrize(
    "kw",
    [
        {"due_date": None},  # ni fecha ni atajo
        {"months": 2},  # ambas a la vez
        {"due_date": None, "months": 4},  # atajo no permitido
        {"start_date": date(2027, 1, 1)},  # inicio posterior al vencimiento
        {"action_text": "  "},
        {"finding_type": "grave"},
        {"priority": "urgente"},
    ],
)
def test_invalid_create_is_rejected(db, org, kw):
    with pytest.raises(Invalid):
        _create(db, org, **kw)


def test_cannot_add_actions_to_closed_plan(db, org):
    closed = f.plan(db, org["sso"], status="cerrado")
    with pytest.raises(Conflict):
        svc.create(db, org["coord"], closed.id, today=AS_OF, action_text="X", due_date=AS_OF)


def test_unknown_plan_is_404(db, org):
    with pytest.raises(NotFound):
        svc.create(db, org["coord"], 9999, today=AS_OF, action_text="X", due_date=AS_OF)


# ---------- responsable ----------


@pytest.mark.parametrize("who", ["resp", "jefe", "coord2"])  # coordinador de planta: cualquier departamento
def test_valid_responsible(db, org, who):
    assert _create(db, org, responsible_id=org[who].id).responsible_id == org[who].id


@pytest.mark.parametrize("who", ["admin_sso", "admin", "resp_rh", "inactivo", "coord_inactivo"])
def test_invalid_responsible_is_422(db, org, who):
    with pytest.raises(Invalid):
        _create(db, org, responsible_id=org[who].id)
    with pytest.raises(Invalid):
        _create(db, org, responsible_id=9999)


def test_coordinator_cannot_assign_to_self(db, org):
    """Sus propias acciones las gestiona otro aprobador (§2.1)."""
    with pytest.raises(Forbidden):
        _create(db, org, responsible_id=org["coord"].id)
    a = _create(db, org, responsible_id=org["resp"].id)
    with pytest.raises(Forbidden):
        svc.update(db, org["coord"], a.id, {"responsible_id": org["coord"].id})


def test_reassign(db, org):
    a = _create(db, org, responsible_id=org["resp"].id)
    svc.update(db, org["coord"], a.id, {"responsible_id": org["resp2"].id})
    [log] = _audit(db, "update")
    assert log.diff == {"responsible_id": [org["resp"].id, org["resp2"].id]}
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], a.id, {"responsible_id": org["resp_rh"].id})


def test_cannot_reassign_in_review(db, org):
    a = f.action(db, org["sso"], org["resp"], Status.EN_REVISION, plan=org["plan"])
    with pytest.raises(Conflict):
        svc.update(db, org["coord"], a.id, {"responsible_id": org["resp2"].id})
    svc.update(db, org["coord"], a.id, {"priority": "alta"})  # lo demás sí se edita


# ---------- edición y fechas ----------


def test_due_date_change_requires_reason_and_keeps_original(db, org):
    a = _create(db, org)
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], a.id, {"due_date": date(2027, 1, 15)})
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], a.id, {"due_date": date(2027, 1, 15)}, reason="  ")
    svc.update(db, org["coord"], a.id, {"due_date": date(2027, 1, 15)}, reason="Proveedor retrasó la entrega")
    svc.update(db, org["coord"], a.id, {"due_date": date(2027, 2, 15)}, reason="Segunda prórroga")
    db.expire_all()
    a = db.get(Action, a.id)
    assert (a.due_date, a.original_due_date) == (date(2027, 2, 15), date(2026, 12, 15))
    first, _ = _audit(db, "update")
    assert first.diff == {"due_date": ["2026-12-15", "2027-01-15"], "motivo": "Proveedor retrasó la entrega"}


def test_original_due_date_is_not_editable(db, org):
    a = _create(db, org)
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], a.id, {"original_due_date": date(2027, 1, 1)})


def test_same_due_date_needs_no_reason(db, org):
    a = _create(db, org)
    svc.update(db, org["coord"], a.id, {"due_date": date(2026, 12, 15), "finding": "Hallazgo"})
    [log] = _audit(db, "update")
    assert log.diff == {"finding": [None, "Hallazgo"]}


def test_edit_fields_with_diff(db, org):
    a = _create(db, org)
    svc.update(
        db,
        org["coord"],
        a.id,
        {"action_text": "Nuevo texto", "expected_evidence": "Acta firmada", "finding_type": "mejora"},
    )
    [log] = _audit(db, "update")
    assert log.diff == {
        "action_text": ["Actualizar el procedimiento", "Nuevo texto"],
        "expected_evidence": [None, "Acta firmada"],
        "finding_type": [None, "mejora"],
    }


@pytest.mark.parametrize("who", ["gerencia", "jefe", "resp"])
def test_only_approvers_edit(db, org, who):
    a = _create(db, org, responsible_id=org["resp"].id)
    with pytest.raises(Forbidden):
        svc.update(db, org[who], a.id, {"priority": "alta"})


def test_coordinator_does_not_edit_own_action(db, org):
    a = _create(db, org, who="coord2", responsible_id=org["coord"].id)
    with pytest.raises(Forbidden):
        svc.update(db, org["coord"], a.id, {"due_date": date(2027, 3, 1)}, reason="Me conviene")
    svc.update(db, org["coord2"], a.id, {"priority": "alta"})  # el otro coordinador sí


@pytest.mark.parametrize("status", [Status.COMPLETADA, Status.CANCELADA])
def test_closed_actions_are_frozen(db, org, status):
    a = f.action(db, org["sso"], org["resp"], status, plan=org["plan"])
    with pytest.raises(Conflict):
        svc.update(db, org["coord"], a.id, {"priority": "alta"})
    with pytest.raises(Conflict):
        svc.update_progress(db, org["resp"], a.id, 50)


def test_actions_of_closed_plan_are_frozen(db, org):
    closed = f.plan(db, org["sso"], status="cerrado")
    a = f.action(db, org["sso"], org["resp"], Status.COMPLETADA, plan=closed)
    with pytest.raises(Conflict):
        svc.update(db, org["coord"], a.id, {"finding": "X"})


# ---------- avance ----------


def test_responsible_updates_own_progress(db, org):
    a = _create(db, org, responsible_id=org["resp"].id)
    svc.update_progress(db, org["resp"], a.id, 40)
    db.expire_all()
    assert db.get(Action, a.id).progress_pct == 40
    assert db.get(Action, a.id).status == Status.PENDIENTE  # el avance no cambia el estado
    [log] = _audit(db, "progress")
    assert (log.user_id, log.diff) == (org["resp"].id, {"progress_pct": [None, 40]})


def test_coordinator_updates_progress_of_own_action(db, org):
    a = _create(db, org, who="coord2", responsible_id=org["coord"].id)
    svc.update_progress(db, org["coord"], a.id, 10)


@pytest.mark.parametrize("who", ["resp2", "jefe", "gerencia"])
def test_others_cannot_update_progress(db, org, who):
    a = _create(db, org, responsible_id=org["resp"].id)
    with pytest.raises(Forbidden):
        svc.update_progress(db, org[who], a.id, 40)


@pytest.mark.parametrize("pct", [-1, 101])
def test_progress_out_of_range(db, org, pct):
    a = _create(db, org, responsible_id=org["resp"].id)
    with pytest.raises(Invalid):
        svc.update_progress(db, org["resp"], a.id, pct)


# ---------- casos límite (revisión de dominio) ----------


def test_start_equal_to_due_is_accepted(db, org):
    a = _create(db, org, start_date=date(2026, 12, 15))
    assert a.start_date == a.due_date


def test_update_cannot_invert_dates(db, org):
    a = _create(db, org, start_date=date(2026, 11, 1))
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], a.id, {"due_date": date(2026, 10, 31)}, reason="Adelanto")
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], a.id, {"start_date": date(2026, 12, 16)})


def test_shortcut_without_start_at_month_end(db, org):
    a = svc.create(db, org["coord"], org["plan"].id, today=date(2026, 1, 31), action_text="X", months=1)
    assert a.due_date == date(2026, 2, 28)


def test_progress_of_invisible_action_is_404(db, org):
    a = _create(db, org, responsible_id=org["resp"].id)
    with pytest.raises(NotFound):
        svc.update_progress(db, org["resp_rh"], a.id, 10)


def test_permission_and_frozen_errors_come_before_candidate_validation(db, org):
    own = _create(db, org, who="coord2", responsible_id=org["coord"].id)
    with pytest.raises(Forbidden):
        svc.update(db, org["coord"], own.id, {"responsible_id": org["resp_rh"].id})
    done = f.action(db, org["sso"], org["resp"], Status.COMPLETADA, plan=org["plan"])
    with pytest.raises(Conflict):
        svc.update(db, org["coord"], done.id, {"responsible_id": org["resp_rh"].id})


def test_resending_current_responsible_is_still_validated(db, org):
    """El responsable enviado se valida siempre, aunque coincida con el actual (no se confía en la instantánea)."""
    a = _create(db, org, responsible_id=org["resp"].id)
    svc.update(db, org["coord"], a.id, {"responsible_id": org["resp"].id, "priority": "alta"})
    [log] = _audit(db, "update")
    assert log.diff == {"priority": ["media", "alta"]}

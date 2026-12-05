"""Reprogramar en bloque (decisión del cliente, 2026-12-05; reglas-negocio §1.1): nueva fecha límite con motivo para
varias acciones abiertas de un plan, en una sola transacción. Cada acción queda como un cambio de fecha normal."""

from datetime import date

import pytest
from sqlalchemy import select

from app.domain.condition import Status
from app.models import Action, AuditLog, Notification
from app.services import actions as svc
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from tests import factories as f

AS_OF = f.AS_OF
NEW = date(2027, 1, 22)
REASON = "Retraso del contratista en Infraestructura"


@pytest.fixture
def org(db):
    infra, rh = f.dept(db, "INFRA"), f.dept(db, "RH")
    return {
        "infra": infra,
        "rh": rh,
        "plan": f.plan(db, infra),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "admin": f.user(db, "admin"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={infra: "jefe"}),
        "consulta": f.user(db, memberships={infra: "consulta"}),
        "resp": f.user(db, memberships={infra: "responsable"}),
        "resp2": f.user(db, memberships={infra: "responsable"}),
    }


def _actions(db, org, *specs, plan=None):
    """`specs`: (responsable o None, estado)."""
    return [f.action(db, org["infra"], org[r] if r else None, s, plan=plan or org["plan"]) for r, s in specs]


def _audit(db, entity: str, event: str) -> list[AuditLog]:
    db.expire_all()
    return list(
        db.scalars(
            select(AuditLog).where(AuditLog.entity == entity, AuditLog.event == event).order_by(AuditLog.entity_id)
        )
    )


def _notes(db, kind: str | None = None) -> list[Notification]:
    db.expire_all()
    q = select(Notification).order_by(Notification.user_id)
    if kind:
        q = q.where(Notification.kind == kind)
    return list(db.scalars(q))


def _due(db, action_id: int) -> tuple[date, date]:
    db.expire_all()
    a = db.get(Action, action_id)
    return a.due_date, a.original_due_date


# ---------- servicio ----------


def test_reschedules_each_action_as_a_normal_due_date_change(db, org):
    acts = _actions(db, org, ("resp", Status.PENDIENTE), ("resp", Status.EN_PROGRESO), (None, Status.PENDIENTE))
    result = svc.reschedule(db, org["coord"], org["plan"].id, [a.id for a in acts], NEW, reason=f"  {REASON} ")
    assert (result.changed, result.unchanged) == (3, 0)
    for a in acts:
        assert _due(db, a.id) == (NEW, AS_OF)  # original_due_date no cambia nunca
    logs = _audit(db, "action", "update")
    assert [log.entity_id for log in logs] == [a.id for a in acts]
    assert all(log.diff == {"due_date": [AS_OF.isoformat(), NEW.isoformat()], "motivo": REASON} for log in logs)
    assert all(log.user_id == org["coord"].id for log in logs)
    [plan_log] = _audit(db, "plan", "reschedule_actions")
    assert plan_log.entity_id == org["plan"].id
    assert plan_log.diff == {
        "acciones": [a.id for a in acts],
        "due_date": [None, NEW.isoformat()],
        "motivo": REASON,
    }


def test_action_already_on_that_date_is_left_alone(db, org):
    moved, same = _actions(db, org, ("resp", Status.PENDIENTE), ("resp", Status.PENDIENTE))
    result = svc.reschedule(db, org["coord"], org["plan"].id, [moved.id, same.id], AS_OF, reason=REASON)
    assert (result.changed, result.unchanged) == (0, 2)
    assert _audit(db, "action", "update") == []
    assert _audit(db, "plan", "reschedule_actions") == []  # nada cambió: nada que registrar ni avisar
    assert _notes(db) == []
    db.expire_all()
    db.get(Action, same.id).due_date = NEW
    db.commit()
    result = svc.reschedule(db, org["coord"], org["plan"].id, [moved.id, same.id], NEW, reason=REASON)
    assert (result.changed, result.unchanged) == (1, 1)
    assert [log.entity_id for log in _audit(db, "action", "update")] == [moved.id]
    assert _audit(db, "plan", "reschedule_actions")[0].diff["acciones"] == [moved.id]


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_reason_is_required(db, org, reason):
    [a] = _actions(db, org, ("resp", Status.PENDIENTE))
    with pytest.raises(Invalid, match="motivo"):
        svc.reschedule(db, org["coord"], org["plan"].id, [a.id], NEW, reason=reason)
    assert _due(db, a.id) == (AS_OF, AS_OF)


def test_date_before_an_action_start_rejects_everything(db, org):
    ok, late_start = _actions(db, org, ("resp", Status.PENDIENTE), ("resp", Status.PENDIENTE))
    late_start.start_date = date(2027, 2, 1)
    db.commit()
    with pytest.raises(Invalid, match=f"N.º {late_start.seq}"):
        svc.reschedule(db, org["coord"], org["plan"].id, [ok.id, late_start.id], NEW, reason=REASON)
    assert _due(db, ok.id) == (AS_OF, AS_OF)
    assert _audit(db, "action", "update") == []
    # Igual a la fecha de inicio sí vale (como en el cambio individual).
    svc.reschedule(db, org["coord"], org["plan"].id, [late_start.id], date(2027, 2, 1), reason=REASON)
    assert _due(db, late_start.id)[0] == date(2027, 2, 1)


@pytest.mark.parametrize("frozen", [Status.COMPLETADA, Status.CANCELADA])
def test_closed_actions_reject_everything_with_their_list(db, org, frozen):
    ok, done = _actions(db, org, ("resp", Status.PENDIENTE), ("resp", frozen))
    with pytest.raises(Conflict) as e:
        svc.reschedule(db, org["coord"], org["plan"].id, [ok.id, done.id], NEW, reason=REASON)
    assert [x["id"] for x in e.value.acciones] == [done.id]
    assert e.value.acciones[0]["seq"] == done.seq
    assert _due(db, ok.id) == (AS_OF, AS_OF)


def test_own_action_of_the_coordinator_is_not_editable(db, org):
    ok = _actions(db, org, ("resp", Status.PENDIENTE))[0]
    own = f.action(db, org["infra"], org["coord"], plan=org["plan"])
    with pytest.raises(Conflict) as e:
        svc.reschedule(db, org["coord"], org["plan"].id, [ok.id, own.id], NEW, reason=REASON)
    assert [x["id"] for x in e.value.acciones] == [own.id]
    assert _due(db, ok.id) == (AS_OF, AS_OF)
    # Otro coordinador sí la reprograma.
    svc.reschedule(db, org["coord2"], org["plan"].id, [ok.id, own.id], NEW, reason=REASON)
    assert _due(db, own.id)[0] == NEW


def test_review_actions_are_open_and_can_be_rescheduled(db, org):
    [a] = _actions(db, org, ("resp", Status.EN_REVISION))
    svc.reschedule(db, org["coord"], org["plan"].id, [a.id], NEW, reason=REASON)
    assert _due(db, a.id)[0] == NEW


def test_closed_plan_is_rejected(db, org):
    closed = f.plan(db, org["infra"], status="cerrado")
    [a] = _actions(db, org, ("resp", Status.PENDIENTE), plan=closed)
    with pytest.raises(Conflict, match="cerrado"):
        svc.reschedule(db, org["coord"], closed.id, [a.id], NEW, reason=REASON)


def test_draft_plan_is_rescheduled_without_notices(db, org):
    draft = f.plan(db, org["infra"], status="borrador")
    [a] = _actions(db, org, ("resp", Status.PENDIENTE), plan=draft)
    svc.reschedule(db, org["coord"], draft.id, [a.id], NEW, reason=REASON)
    assert _due(db, a.id)[0] == NEW
    assert _notes(db) == []


def test_actions_of_another_plan_are_rejected(db, org):
    other = f.plan(db, org["infra"])
    [mine] = _actions(db, org, ("resp", Status.PENDIENTE))
    [foreign] = _actions(db, org, ("resp", Status.PENDIENTE), plan=other)
    with pytest.raises(Invalid, match="no pertenece"):
        svc.reschedule(db, org["coord"], org["plan"].id, [mine.id, foreign.id], NEW, reason=REASON)
    with pytest.raises(Invalid, match="no pertenece"):
        svc.reschedule(db, org["coord"], org["plan"].id, [mine.id, 999_999], NEW, reason=REASON)
    assert _due(db, mine.id) == (AS_OF, AS_OF)


@pytest.mark.parametrize("ids", [[], "dup"])
def test_empty_or_repeated_list_is_invalid(db, org, ids):
    [a] = _actions(db, org, ("resp", Status.PENDIENTE))
    with pytest.raises(Invalid):
        svc.reschedule(db, org["coord"], org["plan"].id, [a.id, a.id] if ids == "dup" else ids, NEW, reason=REASON)


@pytest.mark.parametrize("who", ["gerencia", "jefe", "consulta", "resp"])
def test_only_who_edits_actions_can_reschedule(db, org, who):
    """Solo los aprobadores (`can_manage_plans`): coordinador de planta y admin."""
    [a] = _actions(db, org, ("resp2", Status.PENDIENTE))
    with pytest.raises(Forbidden):
        svc.reschedule(db, org[who], org["plan"].id, [a.id], NEW, reason=REASON)


def test_admin_reschedules_like_an_approver_and_is_never_notified(db, org):
    """Decisión del cliente, 2026-12-05 (punto 1): el admin reprograma; los avisos van a los responsables."""
    a, b = _actions(db, org, ("resp", Status.PENDIENTE), ("resp2", Status.EN_PROGRESO))
    result = svc.reschedule(db, org["admin"], org["plan"].id, [a.id, b.id], NEW, reason=REASON)
    assert (result.changed, result.unchanged) == (2, 0)
    assert {log.user_id for log in _audit(db, "action", "update")} == {org["admin"].id}
    [plan_log] = _audit(db, "plan", "reschedule_actions")
    assert plan_log.user_id == org["admin"].id and plan_log.diff["motivo"] == REASON
    assert {n.user_id for n in _notes(db)} == {org["resp"].id, org["resp2"].id}


def test_missing_plan_is_404(db, org):
    with pytest.raises(NotFound):
        svc.reschedule(db, org["coord"], 999_999, [1], NEW, reason=REASON)


# ---------- avisos (§5.1): uno por responsable ----------


def test_one_notice_per_responsible_with_the_count(db, org):
    acts = _actions(
        db,
        org,
        ("resp", Status.PENDIENTE),
        ("resp", Status.EN_PROGRESO),
        ("resp2", Status.PENDIENTE),
        (None, Status.PENDIENTE),
    )
    svc.reschedule(db, org["coord"], org["plan"].id, [a.id for a in acts], NEW, reason=REASON)
    notes = _notes(db)
    assert {n.kind for n in notes} == {"fechas_cambiadas"}  # nunca uno "fecha_cambiada" por acción
    assert {n.user_id: n.data for n in notes} == {
        org["resp"].id: {"acciones": [acts[0].id, acts[1].id], "due_date": NEW.isoformat()},
        org["resp2"].id: {"acciones": [acts[2].id], "due_date": NEW.isoformat()},
    }
    assert all(n.plan_id == org["plan"].id and n.action_id is None for n in notes)
    assert all(REASON not in str(n.data) for n in notes)  # el motivo queda en audit_log, no en el aviso


def test_responsible_with_nothing_changed_gets_no_notice(db, org):
    moved, same = _actions(db, org, ("resp", Status.PENDIENTE), ("resp2", Status.PENDIENTE))
    same.due_date = NEW
    db.commit()
    svc.reschedule(db, org["coord"], org["plan"].id, [moved.id, same.id], NEW, reason=REASON)
    assert [n.user_id for n in _notes(db)] == [org["resp"].id]


def test_rescheduling_twice_notifies_again(db, org):
    [a] = _actions(db, org, ("resp", Status.PENDIENTE))
    svc.reschedule(db, org["coord"], org["plan"].id, [a.id], NEW, reason=REASON)
    svc.reschedule(db, org["coord"], org["plan"].id, [a.id], date(2027, 2, 15), reason=REASON)
    assert len(_notes(db, "fechas_cambiadas")) == 2


# ---------- API ----------


def _post(c, plan_id, **body):
    return c.post(f"/api/v1/plans/{plan_id}/reprogramar", json=body)


def test_api_reschedules_and_reports_counts(db, org, login_as):
    acts = _actions(db, org, ("resp", Status.PENDIENTE), ("resp2", Status.PENDIENTE))
    c = login_as(org["coord"])
    r = _post(c, org["plan"].id, acciones=[a.id for a in acts], fecha_limite="2027-01-22", motivo=REASON)
    assert r.status_code == 200, r.text
    assert r.json() == {"reprogramadas": 2, "sin_cambio": 0}
    detail = c.get(f"/api/v1/plans/{org['plan'].id}").json()
    assert {(x["fecha_limite"], x["fecha_limite_original"]) for x in detail["acciones"]} == {
        ("2027-01-22", AS_OF.isoformat())
    }


def test_api_validation(db, org, login_as):
    [a] = _actions(db, org, ("resp", Status.PENDIENTE))
    c = login_as(org["coord"])
    plan_id = org["plan"].id
    assert _post(c, plan_id, acciones=[a.id], fecha_limite="2027-01-22").status_code == 422  # sin motivo
    assert _post(c, plan_id, acciones=[], fecha_limite="2027-01-22", motivo=REASON).status_code == 422
    assert _post(c, plan_id, acciones=[a.id], motivo=REASON).status_code == 422  # sin fecha
    assert _post(c, plan_id, acciones=[a.id], fecha_limite="2027-01-22", motivo=REASON, x=1).status_code == 422
    r = _post(c, plan_id, acciones=[a.id], fecha_limite="2027-01-22", motivo="   ")
    assert r.status_code == 422 and "motivo" in r.json()["detail"]
    assert _due(db, a.id) == (AS_OF, AS_OF)


def test_api_conflict_lists_the_closed_actions(db, org, login_as):
    ok, done = _actions(db, org, ("resp", Status.PENDIENTE), ("resp", Status.COMPLETADA))
    r = _post(
        login_as(org["coord"]), org["plan"].id, acciones=[ok.id, done.id], fecha_limite="2027-01-22", motivo=REASON
    )
    assert r.status_code == 409
    assert [x["seq"] for x in r.json()["acciones"]] == [done.seq]


@pytest.mark.parametrize(("who", "status"), [("gerencia", 403), ("jefe", 403), ("resp", 403)])
def test_api_others_cannot_reschedule(db, org, login_as, who, status):
    [a] = _actions(db, org, ("resp2", Status.PENDIENTE))
    r = _post(login_as(org[who]), org["plan"].id, acciones=[a.id], fecha_limite="2027-01-22", motivo=REASON)
    assert r.status_code == status


@pytest.mark.parametrize(
    ("who", "plan_status", "expected"),
    [
        ("coord", "activo", True),
        ("coord", "borrador", True),
        ("coord", "cerrado", False),
        ("admin", "activo", True),
        ("admin", "cerrado", False),
        ("gerencia", "activo", False),
        ("jefe", "activo", False),
        ("resp", "activo", False),
    ],
)
def test_plan_says_whether_reschedule_is_offered(db, org, login_as, who, plan_status, expected):
    plan = f.plan(db, org["infra"], status=plan_status)
    c = login_as(org[who])
    assert c.get(f"/api/v1/plans/{plan.id}").json()["reprogramable"] is expected
    assert {p["id"]: p["reprogramable"] for p in c.get("/api/v1/plans").json()}[plan.id] is expected

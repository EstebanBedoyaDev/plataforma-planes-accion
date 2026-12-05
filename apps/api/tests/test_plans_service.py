"""Servicio de planes: solo el coordinador de planta los crea y edita; estados, cierre y audit_log."""

from datetime import date

import pytest
from sqlalchemy import select

from app.domain.condition import Status
from app.models import Audit, AuditLog, Plan
from app.services import plans as svc
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from tests import factories as f

AS_OF = f.AS_OF
END = date(2027, 1, 22)


def _audit(db, event: str) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == "plan", AuditLog.event == event)))


@pytest.fixture
def org(db):
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    return {
        "rh": rh,
        "sso": sso,
        "closed_dept": f.dept(db, "OLD", active=False),
        "admin": f.user(db, "admin"),
        "admin_sso": f.user(db, "admin", {sso: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


def _create(db, org, who="coord", **kw):
    kw = {"department_id": org["sso"].id, "title": "Plan SSO 2026", "start_date": AS_OF, "end_date": END, **kw}
    return svc.create(db, org[who], **kw)


# ---------- alta ----------


def test_coordinator_creates_plan_with_audit(db, org):
    plan = _create(db, org, title="  Plan SSO 2026 ")
    assert (plan.title, plan.status, plan.department_id) == ("Plan SSO 2026", "activo", org["sso"].id)
    [log] = _audit(db, "create")
    assert (log.entity_id, log.user_id) == (plan.id, org["coord"].id)
    assert log.diff == {
        "department_id": [None, org["sso"].id],
        "title": [None, "Plan SSO 2026"],
        "start_date": [None, "2026-10-11"],
        "audit_id": [None, None],
        "end_date": [None, "2027-01-22"],
        "status": [None, "activo"],
    }


def test_create_as_draft_and_with_audit_reference(db, org):
    audit = Audit(kind="anual")
    db.add(audit)
    db.commit()
    plan = _create(db, org, status="borrador", audit_id=audit.id)
    assert (plan.status, plan.audit_id) == ("borrador", audit.id)


@pytest.mark.parametrize("who", ["gerencia", "jefe", "resp"])
def test_only_approvers_create(db, org, who):
    with pytest.raises(Forbidden):
        _create(db, org, who=who)
    assert db.scalars(select(Plan)).all() == []


@pytest.mark.parametrize("who", ["admin", "admin_sso"])
def test_admin_creates_and_edits_plans_like_an_approver(db, org, who):
    plan = _create(db, org, who=who)
    svc.update(db, org[who], plan.id, {"title": "Plan del admin"})
    assert [log.user_id for log in _audit(db, "update")] == [org[who].id]


def test_inactive_department_is_rejected(db, org):
    with pytest.raises(Invalid):
        _create(db, org, department_id=org["closed_dept"].id)
    with pytest.raises(Invalid):
        _create(db, org, department_id=9999)


def test_cannot_create_closed_plan_or_unknown_audit(db, org):
    with pytest.raises(Invalid):
        _create(db, org, status="cerrado")
    with pytest.raises(Invalid):
        _create(db, org, audit_id=9999)
    with pytest.raises(Invalid):
        _create(db, org, title="   ")


# ---------- consulta ----------


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("coord", {"RH", "SSO"}),
        ("gerencia", {"RH", "SSO"}),
        ("admin", {"RH", "SSO"}),  # acceso total, como el Aprobador (2026-12-05)
        ("admin_sso", {"RH", "SSO"}),
        ("jefe", {"SSO"}),
        ("resp", {"SSO"}),
        ("resp_rh", {"RH"}),
    ],
)
def test_list_and_detail_filtered_by_department(db, org, who, expected):
    plans = {"RH": f.plan(db, org["rh"]), "SSO": f.plan(db, org["sso"])}
    visible = {p.department_id for p in svc.list_visible(db, org[who])}
    assert visible == {plans[c].department_id for c in expected}
    for code, plan in plans.items():
        if code in expected:
            assert svc.get(db, org[who], plan.id).id == plan.id
        else:
            with pytest.raises(NotFound):  # no revela que existe
                svc.get(db, org[who], plan.id)


# ---------- edición y estados ----------


def test_update_fields_with_diff(db, org):
    plan = f.plan(db, org["sso"])
    svc.update(db, org["coord"], plan.id, {"title": "Plan nuevo", "start_date": date(2026, 11, 1)})
    [log] = _audit(db, "update")
    assert log.diff == {"title": ["Plan SSO", "Plan nuevo"], "start_date": ["2026-10-11", "2026-11-01"]}


def test_update_without_changes_records_nothing(db, org):
    plan = f.plan(db, org["sso"])
    svc.update(db, org["coord"], plan.id, {"title": "Plan SSO"})
    assert _audit(db, "update") == []


@pytest.mark.parametrize("who", ["gerencia", "jefe", "resp"])
def test_only_approvers_edit(db, org, who):
    plan = f.plan(db, org["sso"])
    with pytest.raises(Forbidden):
        svc.update(db, org[who], plan.id, {"title": "X"})


def test_draft_activates_and_never_goes_back(db, org):
    plan = f.plan(db, org["sso"], status="borrador")
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], plan.id, {"status": "cerrado"})
    svc.update(db, org["coord"], plan.id, {"status": "activo"})
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], plan.id, {"status": "borrador"})
    db.expire_all()
    assert db.get(Plan, plan.id).status == "activo"


def test_close_requires_all_actions_closed(db, org):
    plan = f.plan(db, org["sso"])
    f.action(db, org["sso"], org["resp"], Status.COMPLETADA, plan=plan)
    f.action(db, org["sso"], org["resp"], Status.CANCELADA, plan=plan)
    open_ = f.action(db, org["sso"], org["resp"], Status.EN_REVISION, plan=plan)
    with pytest.raises(Conflict) as e:
        svc.update(db, org["coord"], plan.id, {"status": "cerrado"})
    assert [a["id"] for a in e.value.acciones] == [open_.id]
    assert e.value.acciones[0]["plan_id"] == plan.id
    db.expire_all()
    assert db.get(Plan, plan.id).status == "activo"


def test_close_and_reopen_with_reason(db, org):
    plan = f.plan(db, org["sso"])
    f.action(db, org["sso"], org["resp"], Status.COMPLETADA, plan=plan)
    svc.update(db, org["coord"], plan.id, {"status": "cerrado"})
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], plan.id, {"status": "activo"})
    with pytest.raises(Invalid):
        svc.update(db, org["coord"], plan.id, {"status": "activo"}, reason="   ")
    svc.update(db, org["coord"], plan.id, {"status": "activo"}, reason="Hallazgo reabierto por el auditor")
    logs = _audit(db, "update")
    assert [log.diff for log in logs] == [
        {"status": ["activo", "cerrado"]},
        {"status": ["cerrado", "activo"], "motivo": "Hallazgo reabierto por el auditor"},
    ]


def test_closed_plan_is_frozen(db, org):
    plan = f.plan(db, org["sso"], status="cerrado")
    with pytest.raises(Conflict):
        svc.update(db, org["coord"], plan.id, {"title": "Otro"})


def test_cannot_reopen_plan_of_inactive_department(db, org):
    plan = f.plan(db, org["closed_dept"], status="cerrado")
    with pytest.raises(Conflict):
        svc.update(db, org["coord"], plan.id, {"status": "activo"}, reason="Corrección")


def test_unknown_plan_is_404(db, org):
    with pytest.raises(NotFound):
        svc.update(db, org["coord"], 9999, {"title": "X"})

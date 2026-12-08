"""Compromisos de contratistas como plan de acción (decisión del cliente, 2026-12-08; reglas-negocio §11.10).

Cada «No» aceptado (con su fecha de compromiso) es una acción del plan «Compromisos de contratistas», en un
departamento de tipo `contratistas` que crea el sistema (fuera de indicadores, inicio y resúmenes; gerencia sin marca
no lo ve). Responsable: la gestora configurada por el Aprobador en «Revisores por tema».

- Aceptar un «No»: crea la acción; si ya hay una abierta con otra fecha, la reprograma con motivo fijo
  (`original_due_date` no cambia).
- Aceptar un «Sí»: la acción abierta pasa a **completada** sola (avance 100, cumplida el día de la aceptación, «Cómo se
  verificó» = «Verificado en Contratistas», con el revisor como usuario). Excepción a la regla del Aprobador (§2.2.1):
  la verificación es la aceptación del documento, que ya exige que el revisor no lo haya enviado ni subido.
- Aceptar un «N/A», reabrir un «No», requisito que deja de aplicar o contratista desactivado: la acción abierta se
  **cancela** con un comentario fijo.

Todo dentro de la transacción del cambio que lo dispara (sin commit, salvo `set_responsible`). En `audit_log` de esas
acciones nunca va el hallazgo ni la acción (llevan el nombre de la empresa, a veces el de una persona): van
`contractor_id` y `requirement_key` con los demás campos (ajuste del usuario al aprobar el plan, 2026-12-08).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import utcnow
from app.domain import contractor_commitments as cc
from app.domain import contractor_questionnaire as q
from app.domain import permissions as p
from app.domain.condition import Condition, Status
from app.domain.departments import DepartmentKind
from app.domain.plans import PlanStatus
from app.models import (
    Action,
    Comment,
    Contractor,
    ContractorCommitment,
    ContractorSettings,
    ContractorSubmission,
    Department,
    Plan,
    User,
    UserDepartment,
)
from app.services import audit, indicators, notifications
from app.services import plans as plans_service
from app.services.actors import actor_of, forget_contractor_departments
from app.services.errors import Forbidden, Invalid
from app.services.plans import as_json

SETTINGS_ID = 1
CLOSED = (Status.COMPLETADA, Status.CANCELADA)
ORIGIN = "contratistas"


# ---------- configuración ----------


def settings(db: Session, *, lock: bool = False) -> ContractorSettings | None:
    sel = select(ContractorSettings).where(ContractorSettings.id == SETTINGS_ID)
    return db.scalar(sel.with_for_update() if lock else sel)


def _ensure_settings(db: Session) -> ContractorSettings:
    st = settings(db, lock=True)
    if st is None:
        st = ContractorSettings(id=SETTINGS_ID, updated_at=utcnow())
        db.add(st)
        db.flush()
    return st


def _ensure_department(db: Session, actor: User) -> Department:
    dept = db.scalar(
        select(Department).where(Department.kind == DepartmentKind.CONTRATISTAS.value).order_by(Department.id)
    )
    if dept is None:
        code, n = cc.DEPARTMENT_CODE, 1
        while db.scalar(select(Department.id).where(Department.code == code)) is not None:
            n += 1
            code = f"{cc.DEPARTMENT_CODE}{n}"
        dept = Department(
            code=code, name=cc.DEPARTMENT_NAME, kind=DepartmentKind.CONTRATISTAS.value, active=True, warn_days=15
        )
        db.add(dept)
        db.flush()
        audit.record(
            db,
            entity="department",
            entity_id=dept.id,
            event="create",
            user_id=actor.id,
            diff={
                "code": [None, code],
                "name": [None, dept.name],
                "kind": [None, dept.kind],
                "warn_days": [None, dept.warn_days],
                "active": [None, True],
                "origen": ORIGIN,
            },
        )
        forget_contractor_departments(db)
    elif not dept.active:
        dept.active = True
        audit.record(
            db,
            entity="department",
            entity_id=dept.id,
            event="update",
            user_id=actor.id,
            diff={"active": [False, True], "origen": ORIGIN},
        )
    return dept


def _ensure_plan(db: Session, actor: User, st: ContractorSettings, today: date) -> Plan:
    """El plan configurado si sigue abierto; si no (o no hay), uno nuevo, activo, del hoy de la planta al tope de la
    plantilla."""
    plan = db.get(Plan, st.commitments_plan_id) if st.commitments_plan_id else None
    if plan is not None and plan.status != PlanStatus.CERRADO:
        return plan
    dept = _ensure_department(db, actor)
    plan = plans_service.insert(
        db,
        actor,
        department_id=dept.id,
        title=cc.PLAN_TITLE,
        start_date=today,
        end_date=max(q.TEMPLATE.commitment_cap, today),
        status=PlanStatus.ACTIVO,
        extra_diff={"origen": ORIGIN},
    )
    _set_setting(db, actor, st, "commitments_plan_id", plan.id)
    return plan


def _set_setting(db: Session, actor: User, st: ContractorSettings, field: str, value: int | None) -> None:
    before = getattr(st, field)
    if before == value:
        return
    setattr(st, field, value)
    st.updated_at = utcnow()
    audit.record(
        db,
        entity="contractor_settings",
        entity_id=st.id,
        event="update",
        user_id=actor.id,
        diff={field: [before, value]},
    )


def _responsible(db: Session, st: ContractorSettings, plan: Plan) -> User | None:
    """La gestora configurada, si todavía puede ser responsable en el departamento del plan."""
    if st.commitments_responsible_id is None:
        return None
    user = db.get(User, st.commitments_responsible_id)
    if user is None or not user.active or not user.contractor_manager:
        return None
    return user if p.can_be_responsible(actor_of(user), plan.department_id) else None


@dataclass(frozen=True)
class ResponsibleView:
    responsible: User | None
    candidates: list[User]
    plan_id: int | None


def responsible_view(db: Session, actor: User) -> ResponsibleView:
    if not p.can_manage_topic_reviewers(actor_of(actor)):
        raise Forbidden
    from app.services.contractor_answers import active_managers  # evita el ciclo de importación

    st = settings(db)
    plan = db.get(Plan, st.commitments_plan_id) if st and st.commitments_plan_id else None
    # Solo si todavía puede serlo (activa, con la marca y la membresía): si no, la pantalla avisa «Sin responsable»
    responsible = _responsible(db, st, plan) if st and plan else None
    return ResponsibleView(responsible, active_managers(db), plan.id if plan else None)


def set_responsible(db: Session, actor: User, user_id: int | None, *, today: date) -> ResponsibleView:
    """Elegir la gestora responsable de los compromisos (Aprobador). Crea si falta el departamento y el plan, le da la
    membresía `responsable` y le pasa las acciones abiertas sin responsable o de la gestora anterior. Con commit."""
    if not p.can_manage_topic_reviewers(actor_of(actor)):
        raise Forbidden
    candidate = db.get(User, user_id) if user_id is not None else None
    if user_id is not None and (
        candidate is None
        or not candidate.active
        or not candidate.contractor_manager
        or candidate.global_role == p.GlobalRole.ADMIN
    ):
        raise Invalid("Elige una persona activa con la marca de gestora de contratistas")
    st = _ensure_settings(db)
    if candidate is None:  # quitarla: las acciones nuevas nacen «Sin responsable» (no crea departamento ni plan)
        _set_setting(db, actor, st, "commitments_responsible_id", None)
        db.commit()
        return responsible_view(db, actor)
    plan = _ensure_plan(db, actor, st, today)
    previous = st.commitments_responsible_id
    if candidate is not None:
        membership = db.scalar(
            select(UserDepartment).where(
                UserDepartment.user_id == candidate.id, UserDepartment.department_id == plan.department_id
            )
        )
        if membership is None:
            before = {str(m.department_id): m.role for m in candidate.memberships}
            db.add(UserDepartment(user_id=candidate.id, department_id=plan.department_id, role=p.DeptRole.RESPONSABLE))
            after = {**before, str(plan.department_id): p.DeptRole.RESPONSABLE.value}
            audit.record(
                db,
                entity="user",
                entity_id=candidate.id,
                event="memberships_change",
                user_id=actor.id,
                diff={"departamentos": [dict(sorted(before.items())), dict(sorted(after.items()))], "origen": ORIGIN},
            )
            db.flush()
            db.refresh(candidate)
    _set_setting(db, actor, st, "commitments_responsible_id", candidate.id if candidate else None)
    if candidate is not None:
        open_actions = db.scalars(
            select(Action)
            .where(
                Action.plan_id == plan.id,
                Action.status.not_in(CLOSED),
                (Action.responsible_id.is_(None)) | (Action.responsible_id == previous),
            )
            .order_by(Action.seq)
            .with_for_update()
        ).all()
        for action in open_actions:
            if action.responsible_id == candidate.id:
                continue
            diff = {"responsible_id": [action.responsible_id, candidate.id], **_ref(db, action)}
            action.responsible_id = candidate.id
            log = audit.record(db, entity="action", entity_id=action.id, event="update", user_id=actor.id, diff=diff)
            notifications.on_assigned(db, action=action, plan=plan, actor_id=actor.id, log=log)
    db.commit()
    return responsible_view(db, actor)


# ---------- acciones ----------


def _ref(db: Session, action: Action) -> dict[str, object]:
    link = db.scalar(select(ContractorCommitment).where(ContractorCommitment.action_id == action.id))
    if link is None:
        return {"origen": ORIGIN}
    return {"contractor_id": link.contractor_id, "requirement_key": link.requirement_key, "origen": ORIGIN}


def _open_link(db: Session, contractor_id: int, key: str) -> ContractorCommitment | None:
    link = db.scalar(
        select(ContractorCommitment)
        .where(ContractorCommitment.contractor_id == contractor_id, ContractorCommitment.requirement_key == key)
        .order_by(ContractorCommitment.id.desc())
        .limit(1)
    )
    if link is None:
        return None
    status = db.scalar(select(Action.status).where(Action.id == link.action_id))
    if status is None or Status(status) in CLOSED:
        return None  # las cerradas no se bloquean
    action = db.get(Action, link.action_id, with_for_update=True, populate_existing=True)
    return link if action is not None and action.status not in CLOSED else None


def open_responsible_id(db: Session, contractor_id: int, key: str) -> int | None:
    """Responsable de la acción abierta del compromiso (sin bloquear): nadie cierra, cancela ni reprograma la suya."""
    return db.scalar(
        select(Action.responsible_id)
        .join(ContractorCommitment, ContractorCommitment.action_id == Action.id)
        .where(
            ContractorCommitment.contractor_id == contractor_id,
            ContractorCommitment.requirement_key == key,
            Action.status.not_in(CLOSED),
        )
        .order_by(ContractorCommitment.id.desc())
        .limit(1)
    )


def _create(db: Session, actor: User, c: Contractor, r: q.Requirement, due: date, today: date) -> ContractorCommitment:
    st = _ensure_settings(db)
    plan = _ensure_plan(db, actor, st, today)
    db.refresh(plan, with_for_update=True)
    responsible = _responsible(db, st, plan)
    last = db.scalar(
        select(Action.seq).where(Action.plan_id == plan.id).order_by(Action.seq.desc()).limit(1).with_for_update()
    )
    values = {
        "category": cc.category_text(r.topic),
        "area": cc.area_text(x.category for x in c.categories),
        "farm": (c.farm or None),
        "start_date": min(today, due),  # aceptado después de su fecha: nunca inicio posterior al límite
        "due_date": due,
        "responsible_id": responsible.id if responsible else None,
    }
    action = Action(
        plan_id=plan.id,
        seq=(last or 0) + 1,
        finding=cc.finding_text(c.name, r.short_name),
        action_text=cc.action_text(r.short_name),
        priority="media",
        original_due_date=due,
        status=Status.PENDIENTE,
        **values,
    )
    db.add(action)
    db.flush()
    link = ContractorCommitment(contractor_id=c.id, requirement_key=r.key, action_id=action.id, created_at=utcnow())
    db.add(link)
    db.flush()
    diff = {
        "plan_id": [None, plan.id],
        "seq": [None, action.seq],
        **{f: [None, as_json(v)] for f, v in values.items()},
        "priority": [None, "media"],
        "original_due_date": [None, as_json(due)],
        "status": [None, Status.PENDIENTE.value],
        "contractor_id": c.id,
        "requirement_key": r.key,
        "origen": ORIGIN,
    }
    log = audit.record(db, entity="action", entity_id=action.id, event="create", user_id=actor.id, diff=diff)
    notifications.on_assigned(db, action=action, plan=plan, actor_id=actor.id, log=log)
    return link


def _reschedule(db: Session, actor: User, link: ContractorCommitment, due: date) -> None:
    action = link.action
    plan = db.get(Plan, action.plan_id)
    diff = {
        "due_date": [as_json(action.due_date), as_json(due)],
        "motivo": cc.RESCHEDULE_REASON,
        "contractor_id": link.contractor_id,
        "requirement_key": link.requirement_key,
        "origen": ORIGIN,
    }
    action.due_date = due
    log = audit.record(db, entity="action", entity_id=action.id, event="update", user_id=actor.id, diff=diff)
    notifications.on_due_changed(db, action=action, plan=plan, actor_id=actor.id, log=log)


def _close(
    db: Session, actor: User, link: ContractorCommitment, target: Status, *, today: date, comment: str | None = None
) -> None:
    action = link.action
    current = Status(action.status)
    changes: dict[str, object] = {}
    if target == Status.COMPLETADA:
        changes = {"progress_pct": 100, "completed_at": today, "completion_note": cc.COMPLETION_NOTE}
    diff: dict[str, object] = {"status": [current.value, target.value]}
    for field, value in changes.items():
        if getattr(action, field) != value:
            diff[field] = [as_json(getattr(action, field)), as_json(value)]
            setattr(action, field, value)
    action.status = target
    if comment is not None:  # texto fijo, sin nombres
        row = Comment(action_id=action.id, user_id=actor.id, body=comment)
        db.add(row)
        db.flush()
        diff["comentario"] = comment
        diff["comment_id"] = row.id
    diff |= {"contractor_id": link.contractor_id, "requirement_key": link.requirement_key, "origen": ORIGIN}
    audit.record(db, entity="action", entity_id=action.id, event="transition", user_id=actor.id, diff=diff)


# ---------- disparadores (dentro de la transacción del cambio) ----------


def on_accepted(
    db: Session, reviewer: User, s: ContractorSubmission, c: Contractor, r: q.Requirement, *, today: date
) -> None:
    _ensure_settings(db)  # orden único de cerrojos: configuración → plan → acciones
    link = _open_link(db, c.id, r.key)
    if s.answer == q.Answer.NO:
        if link is None:
            _create(db, reviewer, c, r, s.commitment_date, today)
        elif link.action.due_date != s.commitment_date:
            _reschedule(db, reviewer, link, s.commitment_date)
    elif link is not None and s.answer == q.Answer.SI:
        _close(db, reviewer, link, Status.COMPLETADA, today=today)
    elif link is not None and s.answer == q.Answer.NA:
        _close(db, reviewer, link, Status.CANCELADA, today=today, comment=cc.CANCEL_NA)


def on_reopened(db: Session, actor: User, s: ContractorSubmission, *, today: date) -> None:
    if s.answer != q.Answer.NO:
        return  # un «Sí» reabierto deja su acción cumplida como historia
    _ensure_settings(db)
    if (link := _open_link(db, s.contractor_id, s.requirement_key)) is not None:
        _close(db, actor, link, Status.CANCELADA, today=today, comment=cc.CANCEL_REOPENED)


def on_contractor_changed(db: Session, actor: User, c: Contractor, *, today: date) -> None:
    """Tras editar la ficha o desactivar: cancela lo que ya no aplica o es de un contratista inactivo."""
    from app.services.contractor_answers import ficha_of, template_of  # evita el ciclo de importación

    keys = db.scalars(
        select(ContractorCommitment.requirement_key)
        .where(ContractorCommitment.contractor_id == c.id)
        .distinct()
        .order_by(ContractorCommitment.requirement_key)
    ).all()
    template, ficha = template_of(c), ficha_of(c)
    if keys:
        _ensure_settings(db)
    for key in keys:
        link = _open_link(db, c.id, key)
        if link is None:
            continue
        r = template.by_key.get(key)
        if not c.active:
            _close(db, actor, link, Status.CANCELADA, today=today, comment=cc.CANCEL_INACTIVE)
        elif r is None or q.applicable(r, ficha) is not q.Applies.YES:
            _close(db, actor, link, Status.CANCELADA, today=today, comment=cc.CANCEL_NOT_APPLICABLE)


# ---------- resumen del módulo ----------


@dataclass(frozen=True)
class CommitmentSummary:
    open: int
    due_soon: int
    overdue: int
    plan_id: int | None  # solo si quien consulta puede ver el plan


def summary(db: Session, actor: User, today: date) -> CommitmentSummary:
    st = settings(db)
    plan = db.get(Plan, st.commitments_plan_id) if st and st.commitments_plan_id else None
    if plan is None:
        return CommitmentSummary(0, 0, 0, None)
    rows = db.scalars(
        select(Action)
        .join(ContractorCommitment, ContractorCommitment.action_id == Action.id)
        .where(Action.plan_id == plan.id, Action.status.not_in(CLOSED))
    ).all()
    conditions = [indicators.timing(a, today).condicion for a in rows]
    visible = p.can_view_department(actor_of(actor), plan.department_id)
    return CommitmentSummary(
        open=len(rows),
        due_soon=conditions.count(Condition.POR_VENCER),
        overdue=conditions.count(Condition.VENCIDA),
        plan_id=plan.id if visible else None,
    )

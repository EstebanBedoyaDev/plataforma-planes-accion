"""Planes (docs/reglas-negocio.md §2): solo los aprobadores (coordinador de planta o admin) los crean y editan;
cada cambio deja diff en audit_log. Los planes no se borran.

- Estados: borrador -> activo -> cerrado, y cerrado -> activo con motivo (app/domain/plans.py).
- Cerrar exige que todas las acciones estén completadas o canceladas (409 con la lista).
- Un plan cerrado está congelado: solo se puede reabrir. El departamento no cambia tras crear el plan.
- Listado y detalle: `can_view_department`. Un plan que el actor no puede ver responde 404 (no revela que existe).

Orden de bloqueos: departamento -> plan -> acciones (el mismo que siguen actions.py y departments.py).
"""

from collections.abc import Mapping
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.domain import permissions as p
from app.domain.condition import Status
from app.domain.plans import ALLOWED, PlanStatus, PlanTransitionError, check_plan_transition, requires_reason
from app.models import Action, Audit, Department, Plan, User, UserDepartment
from app.services import audit, notifications
from app.services.actors import actor_of
from app.services.errors import Conflict, Forbidden, Invalid, NotFound

FIELDS = ("title", "start_date", "end_date", "audit_id", "status")
END_REQUIRED = "La fecha de finalización del plan es obligatoria"
END_BEFORE_START = "La fecha de finalización no puede ser anterior a la fecha de inicio del plan"
NOT_FOUND = "Plan no encontrado"
CLOSED = "El plan está cerrado: para cambiarlo, primero reábrelo"


def can_manage(actor: User) -> bool:
    return p.can_manage_plans(actor_of(actor))


def can_create_actions(actor: User, plan: Plan) -> bool:
    """Lo que la UI ofrece como "Nueva acción": `can_create_action` en el departamento del plan, si no está cerrado."""
    return plan.status != PlanStatus.CERRADO and p.can_create_action(actor_of(actor), plan.department_id)


def can_reschedule(actor: User, plan: Plan) -> bool:
    """«Reprogramar» en bloque (2026-12-05): quien edita acciones (`can_manage_plans`), si el plan no está cerrado.
    Las acciones que entran las decide `can_edit_action` de cada una (no las propias)."""
    return plan.status != PlanStatus.CERRADO and can_manage(actor)


def responsible_required(actor: User, plan: Plan) -> bool:
    """Si al crear una acción en el plan el responsable es obligatorio para el actor
    (`must_assign_responsible_on_create`)."""
    return can_create_actions(actor, plan) and p.must_assign_responsible_on_create(actor_of(actor))


def _require_manage(actor: User) -> None:
    if not can_manage(actor):
        raise Forbidden


def as_json(value: object) -> object:
    """Valor apto para el diff de audit_log (JSON): fechas en ISO."""
    return value.isoformat() if isinstance(value, date) else value


def reason_or_none(reason: str | None) -> str | None:
    return (reason or "").strip() or None


def action_ref(a: Action, plan: Plan) -> dict:
    return {"id": a.id, "plan_id": plan.id, "plan": plan.title, "seq": a.seq}


def _clean(db: Session, field: str, value: object) -> object:
    if field == "title":
        title = str(value or "").strip()
        if not title:
            raise Invalid("El título es obligatorio")
        return title
    if field == "start_date" and value is None:
        raise Invalid("La fecha de inicio es obligatoria")
    if field == "end_date" and value is None:  # una vez puesta no se vacía (fase 8)
        raise Invalid(END_REQUIRED)
    if field == "audit_id" and value is not None and db.get(Audit, value) is None:
        raise Invalid("La auditoría indicada no existe")
    if field == "status":
        try:
            return PlanStatus(value).value
        except ValueError as e:
            raise Invalid("Estado de plan no válido") from e
    return value


def _check_end(start: date, end: date | None) -> None:
    if end is not None and end < start:
        raise Invalid(END_BEFORE_START)


def active_department(db: Session, department_id: int) -> Department:
    dept = db.get(
        Department, department_id, with_for_update=True, populate_existing=True
    )  # una desactivación simultánea espera
    if dept is None or not dept.active:
        raise Invalid("El departamento no existe o está inactivo")
    return dept


# ---------- consulta ----------


def list_visible(
    db: Session, actor: User, *, department_id: int | None = None, status: PlanStatus | None = None
) -> list[Plan]:
    """Filtros opcionales; nunca amplían lo que el actor puede ver."""
    a = actor_of(actor)
    query = select(Plan).options(selectinload(Plan.department)).order_by(Plan.start_date.desc(), Plan.id.desc())
    if department_id is not None:
        query = query.where(Plan.department_id == department_id)
    if status is not None:
        query = query.where(Plan.status == status.value)
    return [plan for plan in db.scalars(query) if p.can_view_department(a, plan.department_id)]


def can_view(actor: User, plan: Plan) -> bool:
    """Si `actor` ve el plan y el detalle de sus acciones. Misma regla para el detalle y para la campana (§5)."""
    return p.can_view_department(actor_of(actor), plan.department_id)


def get(db: Session, actor: User, plan_id: int) -> Plan:
    plan = db.get(Plan, plan_id)
    if plan is None or not can_view(actor, plan):
        raise NotFound(NOT_FOUND)
    return plan


def available_targets(actor: User, plan: Plan) -> list[PlanStatus]:
    """Cambios de estado que la UI ofrece. Cerrar se ofrece aunque haya acciones abiertas: el 409 las lista."""
    if not p.can_manage_plans(actor_of(actor)):
        return []
    current = PlanStatus(plan.status)
    targets = [t for t in PlanStatus if (current, t) in ALLOWED]
    if requires_reason(current, PlanStatus.ACTIVO) and not plan.department.active:  # `update` respondería 409
        targets.remove(PlanStatus.ACTIVO)
    return targets


def possible_responsibles(db: Session, actor: User, plan_id: int) -> list[User]:
    """Usuarios que pueden ser responsables en el departamento del plan (`can_be_responsible`), sin el propio actor
    (nadie se asigna una acción) salvo el jefe del departamento (`can_self_assign`, §2.1). Solo para quien puede
    crear acciones en ese plan (`can_create_action`)."""
    plan = get(db, actor, plan_id)
    a = actor_of(actor)
    if not p.can_create_action(a, plan.department_id):
        raise Forbidden
    exclude = None if p.can_self_assign(a, plan.department_id) else actor.id
    return responsible_candidates(db, plan.department_id, exclude_user_id=exclude)


GROUPING_FIELDS = ("district", "farm", "category", "area")


def suggestions(db: Session, actor: User, plan_id: int) -> dict[str, list[str]]:
    """Valores distintos de distrito, finca, categoría y área ya usados en el departamento del plan (todas sus
    acciones), para el formulario. Solo para quien crea o edita acciones en ese plan; un plan no visible
    responde 404."""
    plan = get(db, actor, plan_id)
    a = actor_of(actor)
    if not (p.can_create_action(a, plan.department_id) or p.can_manage_plans(a)):
        raise Forbidden
    out: dict[str, list[str]] = {}
    for field in GROUPING_FIELDS:
        col = getattr(Action, field)
        out[field] = list(
            db.scalars(
                select(col)
                .join(Plan, Plan.id == Action.plan_id)
                .where(Plan.department_id == plan.department_id, col.is_not(None))
                .distinct()
                .order_by(col)
            )
        )
    return out


def responsible_candidates(db: Session, department_id: int, *, exclude_user_id: int | None) -> list[User]:
    """Quienes pueden ser responsables en el departamento (`can_be_responsible`), sin `exclude_user_id` (el actor:
    nadie se asigna una acción). Sin comprobar permisos: lo hace quien la llama."""
    # Prefiltro en SQL (coordinadores de planta o miembros del departamento); la regla la decide el dominio.
    in_dept = select(UserDepartment.user_id).where(UserDepartment.department_id == department_id)
    users = db.scalars(
        select(User)
        .where(
            User.active.is_(True),
            *([User.id != exclude_user_id] if exclude_user_id is not None else []),
            or_(User.global_role == p.GlobalRole.COORDINADOR_PLANTA, User.id.in_(in_dept)),
        )
        .options(selectinload(User.memberships))
        .order_by(User.full_name)
    )
    return [u for u in users if p.can_be_responsible(actor_of(u), department_id)]


# ---------- alta ----------


def create(
    db: Session,
    actor: User,
    *,
    department_id: int,
    title: str,
    start_date: date,
    end_date: date | None,
    audit_id: int | None = None,
    status: str = PlanStatus.ACTIVO,
) -> Plan:
    """`end_date` (fecha de finalización) es obligatoria en todo plan nuevo (fase 8)."""
    _require_manage(actor)
    if end_date is None:
        raise Invalid(END_REQUIRED)
    active_department(db, department_id)
    plan = insert(
        db,
        actor,
        department_id=department_id,
        title=title,
        start_date=start_date,
        end_date=end_date,
        audit_id=audit_id,
        status=status,
    )
    db.commit()
    return plan


def insert(
    db: Session,
    actor: User,
    *,
    department_id: int,
    title: str,
    start_date: date,
    end_date: date | None = None,
    audit_id: int | None = None,
    status: str = PlanStatus.ACTIVO,
    event: str = "create",
    extra_diff: Mapping[str, object] | None = None,
) -> Plan:
    """Alta sin commit (la usa también el importador, dentro de su transacción). Quien llama comprueba el permiso y
    bloquea el departamento activo (`active_department`)."""
    values = {f: _clean(db, f, v) for f, v in {"title": title, "start_date": start_date, "audit_id": audit_id}.items()}
    values["end_date"] = end_date
    _check_end(values["start_date"], end_date)
    values["status"] = _clean(db, "status", status)
    if values["status"] == PlanStatus.CERRADO:
        raise Invalid("Un plan nuevo empieza en borrador o activo")
    plan = Plan(department_id=department_id, **values)
    db.add(plan)
    db.flush()
    audit.record(
        db,
        entity="plan",
        entity_id=plan.id,
        event=event,
        user_id=actor.id,
        diff={
            "department_id": [None, department_id],
            **{f: [None, as_json(v)] for f, v in values.items()},
            **(extra_diff or {}),
        },
    )
    return plan


# ---------- cambios ----------


def _ensure_all_actions_closed(db: Session, plan: Plan) -> None:
    rows = db.scalars(select(Action).where(Action.plan_id == plan.id).order_by(Action.seq).with_for_update()).all()
    open_ = [a for a in rows if a.status not in (Status.COMPLETADA, Status.CANCELADA)]
    if open_:
        raise Conflict(
            f"El plan tiene {len(open_)} acciones sin completar ni cancelar. Ciérralas antes de cerrar el plan.",
            acciones=[action_ref(a, plan) for a in open_],
        )


def update(db: Session, actor: User, plan_id: int, changes: Mapping[str, object], *, reason: str | None = None) -> Plan:
    """`changes` solo con los campos enviados (FIELDS). Sin cambios efectivos no se audita nada.

    `reason` (motivo) es obligatorio para reabrir un plan cerrado y queda en el diff.
    """
    _require_manage(actor)
    if unknown := set(changes) - set(FIELDS):
        raise Invalid(f"Campos no editables: {', '.join(sorted(unknown))}")
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise NotFound(NOT_FOUND)
    dept = db.get(Department, plan.department_id, with_for_update=True, populate_existing=True)
    db.refresh(plan, with_for_update=True)

    new: dict[str, object] = {}
    for field in FIELDS:
        if field in changes and (value := _clean(db, field, changes[field])) != getattr(plan, field):
            new[field] = value
    if not new:
        return plan
    _check_end(new.get("start_date", plan.start_date), new.get("end_date", plan.end_date))
    diff: dict[str, object] = {f: [as_json(getattr(plan, f)), as_json(v)] for f, v in new.items()}

    current = PlanStatus(plan.status)
    if "status" in new:
        target = PlanStatus(new["status"])
        try:
            check_plan_transition(current, target)
        except PlanTransitionError as e:
            raise Invalid(str(e)) from e
        if requires_reason(current, target):
            if (motivo := reason_or_none(reason)) is None:
                raise Invalid("Para reabrir un plan cerrado indica el motivo")
            if not dept.active:
                raise Conflict("El departamento del plan está inactivo: no se puede reabrir")
            diff["motivo"] = motivo
        if target == PlanStatus.CERRADO:
            _ensure_all_actions_closed(db, plan)
    elif current == PlanStatus.CERRADO:
        raise Conflict(CLOSED)

    for field, value in new.items():
        setattr(plan, field, value)
    log = audit.record(db, entity="plan", entity_id=plan.id, event="update", user_id=actor.id, diff=diff)
    if "status" in new and current == PlanStatus.BORRADOR and new["status"] == PlanStatus.ACTIVO:
        notifications.on_plan_activated(db, plan=plan, actor_id=actor.id, log=log)
    db.commit()
    return plan

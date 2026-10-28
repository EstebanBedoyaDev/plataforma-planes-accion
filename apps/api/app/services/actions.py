"""Acciones (docs/reglas-negocio.md §1, §1.1 y §2): alta y edición por el coordinador de planta; el responsable
solo actualiza el avance de las suyas. Cada cambio deja diff en audit_log. Las acciones no se borran (se cancelan,
PR 4b); los cambios de estado no van aquí.

- `seq` = siguiente del plan, con el plan bloqueado (FOR UPDATE): dos altas simultáneas no chocan.
- Plazo: `due_date` explícita o atajo +1/+2/+3 meses (app/domain/dates.py) desde `start_date` o `today` (hoy en
  la planta, lo pasa el router). `original_due_date` = `due_date` al crear y no cambia nunca.
- Cambiar `due_date` exige motivo, que queda en el diff.
- Responsable: `can_be_responsible` sobre el candidato leído con bloqueo. No se cambia en `en_revision`. Un
  coordinador no se asigna acciones ni edita las suyas: las gestiona otro coordinador (`can_edit_action`).
- Acciones completadas o canceladas y las de un plan cerrado están congeladas (409).

Orden de bloqueos: plan -> candidato a responsable (usuario y membresías) -> acción. Es compatible con el de
users.py (usuario -> sus acciones) y con el de plans.py / departments.py (departamento -> plan -> acciones).
"""

from collections.abc import Mapping
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain import permissions as p
from app.domain.condition import Status
from app.domain.dates import shortcut_due_date
from app.domain.plans import PlanStatus
from app.models import Action, Plan, User, UserDepartment
from app.services import audit
from app.services.actors import actor_of
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.plans import as_json, reason_or_none

FIELDS = (
    "finding",
    "action_text",
    "expected_evidence",
    "finding_type",
    "priority",
    "start_date",
    "due_date",
    "responsible_id",
)
FINDING_TYPES = ("nc_mayor", "nc_menor", "observacion", "nc_interna", "mejora")
PRIORITIES = ("alta", "media", "baja")
NOT_FOUND = "Acción no encontrada"
SELF_ASSIGN = "No puedes asignarte una acción: la asigna y la gestiona otro coordinador de planta"


def _clean(field: str, value: object) -> object:
    if field == "action_text":
        text = str(value or "").strip()
        if not text:
            raise Invalid("La acción es obligatoria")
        return text
    if field in ("finding", "expected_evidence"):
        return (str(value).strip() or None) if value is not None else None
    if field == "finding_type" and value is not None and value not in FINDING_TYPES:
        raise Invalid("Tipo de hallazgo no válido")
    if field == "priority" and value not in PRIORITIES:
        raise Invalid("Prioridad no válida")
    if field == "due_date" and value is None:
        raise Invalid("La fecha límite es obligatoria")
    return value


def _check_dates(start_date: date | None, due_date: date) -> None:
    if start_date is not None and start_date > due_date:
        raise Invalid("La fecha de inicio no puede ser posterior a la fecha límite")


def _check_responsible(db: Session, actor: User, candidate_id: int | None, department_id: int) -> None:
    """Valida el candidato leído con bloqueo: una desactivación o un cambio de membresía simultáneo espera."""
    if candidate_id is None:
        return
    if candidate_id == actor.id:
        raise Forbidden(SELF_ASSIGN)
    candidate = db.scalar(
        select(User).where(User.id == candidate_id).with_for_update().execution_options(populate_existing=True)
    )
    if candidate is None:
        raise Invalid("El responsable indicado no existe")
    memberships = db.scalars(
        select(UserDepartment)
        .where(UserDepartment.user_id == candidate.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    resulting = actor_of(candidate, memberships={m.department_id: m.role for m in memberships})
    if not p.can_be_responsible(resulting, department_id):
        raise Invalid(
            "El responsable debe ser un usuario activo del departamento del plan o un coordinador de planta "
            "(nunca un administrador)"
        )


def _ensure_can_edit(a: p.Actor, actor: User, plan: Plan, action: Action) -> None:
    if not p.can_edit_action(a, actor_is_responsible=action.responsible_id == actor.id):
        raise Forbidden("No puedes editar una acción de la que eres responsable: la gestiona otro coordinador")
    _ensure_editable(plan, action)


def _ensure_editable(plan: Plan, action: Action) -> None:
    if plan.status == PlanStatus.CERRADO:
        raise Conflict("El plan está cerrado: sus acciones no se pueden modificar")
    if action.status in (Status.COMPLETADA, Status.CANCELADA):
        raise Conflict("La acción está completada o cancelada: para cambiarla, primero reábrela o reactívala")


# ---------- alta ----------


def create(
    db: Session,
    actor: User,
    plan_id: int,
    *,
    today: date,
    action_text: str,
    due_date: date | None = None,
    months: int | None = None,
    finding: str | None = None,
    expected_evidence: str | None = None,
    finding_type: str | None = None,
    priority: str = "media",
    start_date: date | None = None,
    responsible_id: int | None = None,
) -> Action:
    """`due_date` o `months` (atajo +1/+2/+3), exactamente uno. Con commit."""
    if not p.can_manage_plans(actor_of(actor)):
        raise Forbidden
    if (due_date is None) == (months is None):
        raise Invalid("Indica la fecha límite o un atajo de plazo (+1, +2 o +3 meses), no ambos")
    if months is not None:
        try:
            due_date = shortcut_due_date(start_date, today=today, months=months)
        except ValueError as e:
            raise Invalid("Atajo de plazo no válido: se permite +1, +2 o +3 meses") from e
    values = {
        f: _clean(f, v)
        for f, v in {
            "finding": finding,
            "action_text": action_text,
            "expected_evidence": expected_evidence,
            "finding_type": finding_type,
            "priority": priority,
            "start_date": start_date,
            "due_date": due_date,
            "responsible_id": responsible_id,
        }.items()
    }
    _check_dates(values["start_date"], values["due_date"])

    plan = db.get(Plan, plan_id, with_for_update=True, populate_existing=True)
    if plan is None:
        raise NotFound("Plan no encontrado")
    if plan.status == PlanStatus.CERRADO:
        raise Conflict("El plan está cerrado: no se le pueden añadir acciones")
    _check_responsible(db, actor, values["responsible_id"], plan.department_id)

    # Lectura con bloqueo: en REPEATABLE READ una sin bloqueo vería la instantánea previa a esperar por el plan.
    last = db.scalar(
        select(Action.seq).where(Action.plan_id == plan.id).order_by(Action.seq.desc()).limit(1).with_for_update()
    )
    seq = (last or 0) + 1
    action = Action(plan_id=plan.id, seq=seq, original_due_date=values["due_date"], status=Status.PENDIENTE, **values)
    db.add(action)
    try:
        db.flush()
    except IntegrityError as e:  # respaldo: UNIQUE (plan_id, seq)
        db.rollback()
        raise Conflict("Otra acción se creó a la vez en este plan; vuelve a intentarlo") from e
    diff = {
        "plan_id": [None, plan.id],
        "seq": [None, seq],
        **{f: [None, as_json(v)] for f, v in values.items()},
        "original_due_date": [None, as_json(values["due_date"])],
        "status": [None, Status.PENDIENTE.value],
    }
    if months is not None:
        diff["plazo_meses"] = months
    audit.record(db, entity="action", entity_id=action.id, event="create", user_id=actor.id, diff=diff)
    db.commit()
    return action


# ---------- cambios ----------


def update(
    db: Session, actor: User, action_id: int, changes: Mapping[str, object], *, reason: str | None = None
) -> Action:
    """`changes` solo con los campos enviados (FIELDS). `reason` (motivo) es obligatorio si cambia `due_date`."""
    a = actor_of(actor)
    if not p.can_manage_plans(a):
        raise Forbidden
    if unknown := set(changes) - set(FIELDS):
        raise Invalid(f"Campos no editables: {', '.join(sorted(unknown))}")
    new_values = {f: _clean(f, v) for f, v in changes.items()}

    action = db.get(Action, action_id)
    if action is None:
        raise NotFound(NOT_FOUND)
    plan = db.get(Plan, action.plan_id, with_for_update=True, populate_existing=True)
    _ensure_can_edit(a, actor, plan, action)  # aviso temprano (403/409) antes de bloquear al candidato
    if new_values.get("responsible_id") is not None:
        # Siempre, aunque parezca el mismo: la instantánea de `action` puede ser anterior al cerrojo.
        _check_responsible(db, actor, new_values["responsible_id"], plan.department_id)
    db.refresh(action, with_for_update=True)
    _ensure_can_edit(a, actor, plan, action)  # de nuevo con la fila bloqueada

    new = {f: v for f, v in new_values.items() if v != getattr(action, f)}
    if not new:
        return action
    if "responsible_id" in new and action.status == Status.EN_REVISION:
        raise Conflict(
            "No se cambia el responsable de una acción en revisión: primero se rechaza la evidencia y luego se reasigna"
        )
    _check_dates(new.get("start_date", action.start_date), new.get("due_date", action.due_date))
    diff: dict[str, object] = {f: [as_json(getattr(action, f)), as_json(v)] for f, v in new.items()}
    if "due_date" in new:
        if (motivo := reason_or_none(reason)) is None:
            raise Invalid("Para cambiar la fecha límite indica el motivo")
        diff["motivo"] = motivo

    for field, value in new.items():
        setattr(action, field, value)
    audit.record(db, entity="action", entity_id=action.id, event="update", user_id=actor.id, diff=diff)
    db.commit()
    return action


def update_progress(db: Session, actor: User, action_id: int, progress_pct: int) -> Action:
    """Avance manual (0–100). Lo actualiza el responsable de la acción o un coordinador que pueda editarla."""
    if not 0 <= progress_pct <= 100:
        raise Invalid("El avance debe estar entre 0 y 100")
    action = db.get(Action, action_id)
    if action is None:
        raise NotFound(NOT_FOUND)
    plan = db.get(Plan, action.plan_id, with_for_update=True, populate_existing=True)
    db.refresh(action, with_for_update=True)
    a, own = actor_of(actor), action.responsible_id == actor.id
    if not own and not p.can_view_department(a, plan.department_id):
        raise NotFound(NOT_FOUND)  # como en plans.get: no revela que existe
    if not p.can_update_progress(a, actor_is_responsible=own):
        raise Forbidden
    _ensure_editable(plan, action)
    if action.progress_pct == progress_pct:
        return action
    diff = {"progress_pct": [action.progress_pct, progress_pct]}
    action.progress_pct = progress_pct
    audit.record(db, entity="action", entity_id=action.id, event="progress", user_id=actor.id, diff=diff)
    db.commit()
    return action

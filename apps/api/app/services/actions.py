"""Acciones (docs/reglas-negocio.md §1, §1.1 y §2): alta por el coordinador de planta o el jefe del departamento
del plan (`can_create_action`); edición solo por el coordinador de planta; el responsable solo actualiza el avance
de las suyas. Cada cambio deja diff en audit_log. Las acciones no se borran: se cancelan.

- `seq` = siguiente del plan, con el plan bloqueado (FOR UPDATE): dos altas simultáneas no chocan.
- Plazo: `due_date` explícita o atajo +1/+2/+3 meses (app/domain/dates.py) desde `start_date` o `today` (hoy en
  la planta, lo pasa el router). `original_due_date` = `due_date` al crear y no cambia nunca.
- Cambiar `due_date` exige motivo, que queda en el diff. `reschedule` lo hace en bloque (2026-12-05) con las mismas
  reglas, todo o nada, y un aviso por responsable.
- Responsable: `can_be_responsible` sobre el candidato leído con bloqueo. No se cambia en `en_revision`. Nadie se
  asigna una acción a sí mismo, salvo el jefe del departamento al crearla (`can_self_assign`, 2026-11-24); un
  coordinador no edita las suyas: las gestiona otro coordinador (`can_edit_action`).
- Acciones completadas o canceladas y las de un plan cerrado están congeladas (409).

- Cumplimiento marcado por el aprobador (decisión del cliente, 2026-11-28; `EVIDENCIAS_HABILITADAS=false`, por
  defecto): "Marcar cumplida" pasa a `completada` con `completed_at` = fecha de cumplimiento (por defecto hoy; desde
  en revisión, la fecha de envío), `progress_pct` = 100 y la nota "Cómo se verificó" opcional. El avance manual llega
  hasta 99 %: el 100 % solo se registra al marcarla cumplida. Sin avisos de revisión mientras estén apagadas.
- Cambios de estado (`transition`): reglas en app/domain/workflow.py; solo en planes activos. Las transiciones no
  reservadas las hace solo el responsable actual. Fechas (§3): enviar fija `submitted_at` = hoy; aprobar fija
  `completed_at` = `submitted_at` (la demora del revisor no penaliza); rechazar, cancelar en revisión y reabrir
  vacían las fechas que correspondan. Aprobar, rechazar o cancelar resuelve las evidencias pendientes. Reactivar o
  reabrir deja la acción sin responsable si el suyo ya no puede serlo (inactivo, sin membresía, admin).

Orden de bloqueos: plan -> candidato a responsable (usuario y membresías) -> acción -> sus evidencias. Es
compatible con el de users.py (usuario -> sus acciones) y con el de plans.py / departments.py (departamento -> plan
-> acciones). La subida y el retiro de evidencias (app/services/evidences.py) siguen el mismo orden: plan -> acción
-> sus evidencias.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager, joinedload

from app.config import evidences_enabled, utcnow
from app.domain import permissions as p
from app.domain.completion import CompletionError, check_completion, clean_note
from app.domain.condition import Status
from app.domain.dates import shortcut_due_date
from app.domain.plans import OPEN_ACTION_STATUSES, PlanStatus
from app.domain.workflow import (
    ALLOWED,
    PLANT_COORDINATOR_ONLY,
    TransitionError,
    TransitionForbidden,
    available_targets,
    check_transition,
    is_mark_done,
)
from app.models import Action, Comment, Evidence, Plan, User, UserDepartment
from app.services import audit, notifications
from app.services import plans as plans_service
from app.services.actors import actor_of
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.plans import as_json, reason_or_none

FIELDS = (
    "finding",
    "action_text",
    "expected_evidence",
    "finding_type",
    "priority",
    "district",
    "farm",
    "category",
    "area",
    "start_date",
    "due_date",
    "responsible_id",
)
FINDING_TYPES = ("nc_mayor", "nc_menor", "observacion", "nc_interna", "mejora")
PRIORITIES = ("alta", "media", "baja")
GROUPING_MAX = 100  # distrito, finca, categoría y área (String(100))
GROUPING_LABELS = {"district": "El distrito", "farm": "La finca", "category": "La categoría", "area": "El área"}
NOT_FOUND = "Acción no encontrada"
# Reactivar y reabrir: vuelven a abrir la acción, con su responsable revalidado
REVIVE = {(Status.CANCELADA, Status.PENDIENTE), (Status.COMPLETADA, Status.EN_PROGRESO)}
PROGRESS_OPEN_MAX = 99  # evidencias apagadas: el 100 % solo al marcarla cumplida (lo hace un aprobador)
SELF_ASSIGN = "No puedes asignarte una acción a ti mismo: elige a otra persona como responsable"


def _clean(field: str, value: object) -> object:
    if field == "action_text":
        text = str(value or "").strip()
        if not text:
            raise Invalid("La acción es obligatoria")
        return text
    if field in ("finding", "expected_evidence"):
        return (str(value).strip() or None) if value is not None else None
    if field in GROUPING_LABELS:
        text = " ".join(str(value).split()) if value is not None else ""
        if len(text) > GROUPING_MAX:
            raise Invalid(f"{GROUPING_LABELS[field]} admite como máximo {GROUPING_MAX} caracteres")
        return text or None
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


def _lock_candidate(db: Session, user_id: int) -> p.Actor | None:
    """El usuario y sus membresías leídos con bloqueo: una desactivación o un cambio de membresía simultáneo espera."""
    candidate = db.scalar(
        select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True)
    )
    if candidate is None:
        return None
    memberships = db.scalars(
        select(UserDepartment)
        .where(UserDepartment.user_id == candidate.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return actor_of(candidate, memberships={m.department_id: m.role for m in memberships})


def check_responsible(
    db: Session, actor: User, candidate_id: int | None, department_id: int, *, allow_self: bool = False
) -> None:
    """Valida el candidato leído con bloqueo (`_lock_candidate`). `allow_self` solo al crear (jefe, §2.1)."""
    if candidate_id is None:
        return
    if candidate_id == actor.id and not allow_self:
        raise Forbidden(SELF_ASSIGN)
    resulting = _lock_candidate(db, candidate_id)
    if resulting is None:
        raise Invalid("El responsable indicado no existe")
    if not p.can_be_responsible(resulting, department_id):
        raise Invalid(
            "El responsable debe ser un usuario activo del departamento del plan o un aprobador "
            "(nunca un administrador)"
        )


def _ensure_can_edit(a: p.Actor, actor: User, plan: Plan, action: Action) -> None:
    if not p.can_edit_action(a, actor_is_responsible=action.responsible_id == actor.id):
        raise Forbidden("No puedes editar una acción de la que eres responsable: la gestiona otro aprobador")
    _ensure_editable(plan, action)


def _frozen(plan: Plan, action: Action) -> bool:
    return plan.status == PlanStatus.CERRADO or action.status in (Status.COMPLETADA, Status.CANCELADA)


def _ensure_editable(plan: Plan, action: Action) -> None:
    if plan.status == PlanStatus.CERRADO:
        raise Conflict("El plan está cerrado: sus acciones no se pueden modificar")
    if action.status in (Status.COMPLETADA, Status.CANCELADA):
        raise Conflict("La acción está completada o cancelada: para cambiarla, primero reábrela o reactívala")


# ---------- lo que la UI puede ofrecer ----------


@dataclass(frozen=True)
class Caps:
    """Lo que `actor` puede hacer ahora con una acción, con las mismas reglas que aplican los cambios. La UI solo
    oculta lo que no aplica; cada petición se vuelve a decidir en el servicio."""

    transiciones: tuple[Status, ...]
    editable: bool  # campos y responsable (`update`)
    avance_editable: bool  # `update_progress`
    responsable_editable: bool  # además, no en revisión (§2.2)
    evidencia_subible: bool = False  # `can_upload_evidence` (§2.4), solo con las evidencias encendidas
    evidencias: tuple["EvidenceView", ...] = ()  # vacío con las evidencias apagadas
    nota_visible: bool = False  # `can_view_completion_note`
    marcar_cumplida: bool = False  # el paso a completada pide fecha de cumplimiento y nota (`is_mark_done`)


@dataclass(frozen=True)
class EvidenceView:
    """Una evidencia con lo que el actor puede hacer con ella. Sin `descargable`, la API no muestra el nombre del
    archivo, quién la subió ni el comentario de revisión (§2.4: mínimo necesario)."""

    evidence: Evidence
    descargable: bool
    retirable: bool


def evidence_view(a: p.Actor, actor: User, plan: Plan, action: Action, ev: Evidence) -> EvidenceView:
    uploader, own = ev.uploaded_by == actor.id, action.responsible_id == actor.id
    return EvidenceView(
        evidence=ev,
        descargable=p.can_download_evidence(
            a, department_id=plan.department_id, actor_is_responsible=own, actor_is_uploader=uploader
        ),
        retirable=p.can_withdraw_evidence(
            a,
            department_id=plan.department_id,
            actor_is_uploader=uploader,
            review_status=ev.review_status,
            action_status=action.status,
            plan_status=plan.status,
        ),
    )


def capabilities(db: Session, actor: User, actions: Iterable[Action]) -> dict[int, Caps]:
    """Una consulta de evidencias para todas las acciones. Sin bloqueos: es solo para mostrar."""
    actions = list(actions)
    a = actor_of(actor)
    coord = p.is_plant_coordinator(a)
    enabled = evidences_enabled()
    pending: set[int] = set()
    uploaded: set[int] = set()
    by_action: dict[int, list[Evidence]] = {}
    if actions:
        for ev in db.scalars(
            select(Evidence)
            .where(Evidence.action_id.in_([x.id for x in actions]))
            .options(joinedload(Evidence.uploader), joinedload(Evidence.reviewer))
            .order_by(Evidence.id)
        ):
            by_action.setdefault(ev.action_id, []).append(ev)
            if ev.review_status == "pendiente":
                pending.add(ev.action_id)
            if ev.uploaded_by == actor.id:
                uploaded.add(ev.action_id)
    out: dict[int, Caps] = {}
    for action in actions:
        plan, own = action.plan, action.responsible_id == actor.id
        visible = own or p.can_view_department(a, plan.department_id)
        targets: tuple[Status, ...] = ()
        if visible and plan.status == PlanStatus.ACTIVO:
            targets = tuple(
                available_targets(
                    Status(action.status),
                    is_plant_coordinator=coord,
                    has_responsible=action.responsible_id is not None,
                    actor_is_responsible=own,
                    has_pending_evidence=action.id in pending,
                    actor_uploaded_any_evidence=action.id in uploaded,
                    evidences_enabled=enabled,
                )
            )
        frozen = _frozen(plan, action)
        editable = visible and not frozen and p.can_edit_action(a, actor_is_responsible=own)
        out[action.id] = Caps(
            transiciones=targets,
            editable=editable,
            avance_editable=visible and not frozen and p.can_update_progress(a, actor_is_responsible=own),
            responsable_editable=editable and action.status != Status.EN_REVISION,
            evidencia_subible=enabled
            and p.can_upload_evidence(
                a,
                department_id=plan.department_id,
                actor_is_responsible=own,
                action_status=action.status,
                plan_status=plan.status,
            ),
            evidencias=tuple(evidence_view(a, actor, plan, action, ev) for ev in by_action.get(action.id, []))
            if enabled
            else (),
            nota_visible=p.can_view_completion_note(a, department_id=plan.department_id, actor_is_responsible=own),
            marcar_cumplida=is_mark_done(Status(action.status), Status.COMPLETADA, evidences_enabled=enabled),
        )
    return out


def in_visible_active_plans(db: Session, actor: User, *where) -> list[Action]:
    """Acciones de planes activos que el actor ve (`can_view_department`), con plan, departamento y responsable
    cargados. `where` puede filtrar por columnas de `Plan` (ya va unido)."""
    a = actor_of(actor)
    rows = db.scalars(
        select(Action)
        .join(Plan, Plan.id == Action.plan_id)
        .where(Plan.status == PlanStatus.ACTIVO, *where)
        .options(
            contains_eager(Action.plan).joinedload(Plan.department),
            joinedload(Action.responsible),
        )
        .order_by(Action.due_date, Plan.id, Action.seq)
    )
    return [x for x in rows if p.can_view_department(a, x.plan.department_id)]


def list_mine(db: Session, actor: User) -> list[Action]:
    """Acciones abiertas de las que `actor` es responsable, en planes activos que puede ver."""
    return in_visible_active_plans(
        db, actor, Action.responsible_id == actor.id, Action.status.in_(OPEN_ACTION_STATUSES)
    )


def list_to_review(db: Session, actor: User) -> list[Action]:
    """Acciones en revisión que `actor` puede aprobar ahora (no las propias ni las que tienen evidencia suya)."""
    if not p.is_plant_coordinator(actor_of(actor)):
        return []
    rows = in_visible_active_plans(db, actor, Action.status == Status.EN_REVISION)
    caps = capabilities(db, actor, rows)
    rows = [x for x in rows if Status.COMPLETADA in caps[x.id].transiciones]
    return sorted(rows, key=lambda x: (x.submitted_at is None, x.submitted_at or date.min, x.plan_id, x.seq))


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
    district: str | None = None,
    farm: str | None = None,
    category: str | None = None,
    area: str | None = None,
) -> Action:
    """`due_date` o `months` (atajo +1/+2/+3), exactamente uno. Con commit.

    El permiso se comprueba antes de validar y de bloquear el plan (quien no puede crear no lo bloquea): un plan
    que el actor no ve responde 404 (como `plans.get`) y uno visible sin permiso de alta, 403. El departamento de
    un plan no cambia, así que no hace falta volver a comprobarlo tras el bloqueo. Las membresías del actor son
    las de su sesión, como en el resto de servicios: quitarle el rol revoca sus sesiones (`users.set_memberships`)."""
    plan = db.get(Plan, plan_id)
    a = actor_of(actor)
    if plan is None or not p.can_view_department(a, plan.department_id):
        raise NotFound("Plan no encontrado")
    if not p.can_create_action(a, plan.department_id):
        raise Forbidden
    if responsible_id is None and p.must_assign_responsible_on_create(a):
        raise Invalid("Indica el responsable de la acción")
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
            "district": district,
            "farm": farm,
            "category": category,
            "area": area,
            "start_date": start_date,
            "due_date": due_date,
            "responsible_id": responsible_id,
        }.items()
    }
    _check_dates(values["start_date"], values["due_date"])

    db.refresh(plan, with_for_update=True)
    if plan.status == PlanStatus.CERRADO:
        raise Conflict("El plan está cerrado: no se le pueden añadir acciones")
    check_responsible(
        db, actor, values["responsible_id"], plan.department_id, allow_self=p.can_self_assign(a, plan.department_id)
    )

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
    log = audit.record(db, entity="action", entity_id=action.id, event="create", user_id=actor.id, diff=diff)
    notifications.on_assigned(db, action=action, plan=plan, actor_id=actor.id, log=log)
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
        check_responsible(db, actor, new_values["responsible_id"], plan.department_id)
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
    log = audit.record(db, entity="action", entity_id=action.id, event="update", user_id=actor.id, diff=diff)
    if new.get("responsible_id") is not None:
        notifications.on_assigned(db, action=action, plan=plan, actor_id=actor.id, log=log)
    elif "due_date" in new:  # al responsable nuevo le basta "asignada" (con la fecha vigente)
        notifications.on_due_changed(db, action=action, plan=plan, actor_id=actor.id, log=log)
    db.commit()
    return action


@dataclass(frozen=True)
class RescheduleResult:
    changed: int  # acciones con la fecha límite nueva
    unchanged: int  # ya tenían esa fecha: sin cambio ni entrada en audit_log


def reschedule(
    db: Session, actor: User, plan_id: int, action_ids: Iterable[int], due_date: date, *, reason: str | None
) -> RescheduleResult:
    """Reprogramar en bloque (decisión del cliente, 2026-12-05; reglas-negocio §1.1): la misma fecha límite y el mismo
    motivo para varias acciones del plan, todo o nada en una transacción.

    Cada acción queda como un cambio de fecha normal (`update`): mismo permiso (`can_edit_action`, no las propias),
    mismo diff en audit_log y `original_due_date` intacta. Si alguna no se puede (completada, cancelada, propia, de
    otro plan, o con inicio posterior a la fecha nueva) no cambia ninguna. Una entrada del plan resume el cambio y un
    solo aviso por responsable lleva sus acciones (no uno por acción)."""
    a = actor_of(actor)
    if not p.can_manage_plans(a):
        raise Forbidden
    ids = list(action_ids)
    if not ids:
        raise Invalid("Indica al menos una acción para reprogramar")
    if len(set(ids)) != len(ids):
        raise Invalid("Hay acciones repetidas en la lista")
    if due_date is None:
        raise Invalid("La fecha límite es obligatoria")
    if (motivo := reason_or_none(reason)) is None:
        raise Invalid("Para cambiar la fecha límite indica el motivo")

    plan = db.get(Plan, plan_id, with_for_update=True, populate_existing=True)
    if plan is None or not plans_service.can_view(actor, plan):
        raise NotFound(plans_service.NOT_FOUND)
    if plan.status == PlanStatus.CERRADO:
        raise Conflict("El plan está cerrado: sus acciones no se pueden modificar")
    actions = list(
        db.scalars(
            select(Action)
            .where(Action.id.in_(ids), Action.plan_id == plan.id)
            .order_by(Action.id)  # mismo orden de bloqueo en peticiones simultáneas
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    if len(actions) != len(ids):
        raise Invalid("Alguna de las acciones indicadas no pertenece a este plan")
    actions.sort(key=lambda x: x.seq)
    if blocked := [
        x
        for x in actions
        if _frozen(plan, x) or not p.can_edit_action(a, actor_is_responsible=x.responsible_id == actor.id)
    ]:
        raise Conflict(
            "Estas acciones no se pueden reprogramar: están completadas o canceladas, o eres su responsable",
            acciones=[plans_service.action_ref(x, plan) for x in blocked],
        )
    if early := [x for x in actions if x.start_date is not None and x.start_date > due_date]:
        raise Invalid(
            "La nueva fecha límite es anterior a la fecha de inicio de: " + ", ".join(f"N.º {x.seq}" for x in early)
        )

    changed = [x for x in actions if x.due_date != due_date]
    if not changed:
        return RescheduleResult(changed=0, unchanged=len(actions))
    for x in changed:
        diff = {"due_date": [as_json(x.due_date), as_json(due_date)], "motivo": motivo}
        x.due_date = due_date
        audit.record(db, entity="action", entity_id=x.id, event="update", user_id=actor.id, diff=diff)
    log = audit.record(
        db,
        entity="plan",
        entity_id=plan.id,
        event="reschedule_actions",
        user_id=actor.id,
        diff={"acciones": [x.id for x in changed], "due_date": [None, as_json(due_date)], "motivo": motivo},
    )
    notifications.on_actions_rescheduled(db, plan=plan, actions=changed, due_date=due_date, actor_id=actor.id, log=log)
    db.commit()
    return RescheduleResult(changed=len(changed), unchanged=len(actions) - len(changed))


def update_progress(db: Session, actor: User, action_id: int, progress_pct: int) -> Action:
    """Avance manual. Lo actualiza el responsable de la acción o un coordinador de planta que pueda editarla. Con las
    evidencias apagadas, de 0 a 99: el 100 % solo se registra al marcarla cumplida. Con las evidencias encendidas, de
    0 a 100 como antes (el dominio lo muestra como 99 mientras no esté completada)."""
    if not 0 <= progress_pct <= 100:
        raise Invalid("El avance debe estar entre 0 y 100")
    if progress_pct > PROGRESS_OPEN_MAX and not evidences_enabled():
        raise Invalid("El 100 % se registra al marcar la acción como cumplida (lo hace un aprobador)")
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


# ---------- estado ----------


def _review_pending(
    db: Session, actor: User, action: Action, evidences: list[Evidence], outcome: str, comment: str | None
) -> None:
    """Resuelve las evidencias pendientes del ciclo actual (aprobada o rechazada), con su entrada en audit_log."""
    now = utcnow()
    for ev in evidences:
        if ev.review_status != "pendiente":
            continue
        ev.review_status, ev.reviewed_by, ev.reviewed_at = outcome, actor.id, now
        diff: dict[str, object] = {
            "action_id": action.id,
            "review_status": ["pendiente", outcome],
            "reviewed_by": [None, actor.id],
        }
        if comment is not None:
            diff["review_comment"] = [ev.review_comment, comment]
            ev.review_comment = comment
        audit.record(db, entity="evidence", entity_id=ev.id, event="review", user_id=actor.id, diff=diff)


def transition(
    db: Session,
    actor: User,
    action_id: int,
    target: Status,
    *,
    comment: str | None,
    today: date,
    completed_on: date | None = None,
    note: str | None = None,
) -> Action:
    """Cambia el estado de la acción. `today` = hoy en la planta (lo pasa el router). Con commit. `completed_on` y
    `note`: solo al marcarla cumplida (fecha de cumplimiento, por defecto hoy, y "Cómo se verificó")."""
    comment = reason_or_none(comment)
    enabled = evidences_enabled()
    action = db.get(Action, action_id)
    if action is None:
        raise NotFound(NOT_FOUND)
    plan = db.get(Plan, action.plan_id, with_for_update=True, populate_existing=True)
    # Reactivar o reabrir: el responsable pudo dejar de ser válido mientras la acción estaba cerrada (las cerradas no
    # frenan desactivaciones ni cambios de membresía). Se valida antes de bloquear la acción (orden de bloqueos).
    checked_id, still_valid = None, True
    if (action.status, target) in REVIVE and action.responsible_id is not None:
        checked_id = action.responsible_id
        candidate = _lock_candidate(db, checked_id)
        still_valid = candidate is not None and p.can_be_responsible(candidate, plan.department_id)
    db.refresh(action, with_for_update=True)
    if (action.status, target) in REVIVE and action.responsible_id not in (None, checked_id):
        raise Conflict("La acción cambió mientras se procesaba; vuelve a intentarlo")
    a, own = actor_of(actor), action.responsible_id == actor.id
    if not own and not p.can_view_department(a, plan.department_id):
        raise NotFound(NOT_FOUND)  # como en plans.get: no revela que existe
    current = action.status
    if target not in ALLOWED[current]:
        raise Invalid(f"Transición no permitida: {current} -> {target}")
    if (current, target) not in PLANT_COORDINATOR_ONLY:
        if action.responsible_id is None:
            raise Conflict("La acción no tiene responsable: primero asígnala")
        if not own:
            raise Forbidden("Solo el responsable de la acción puede cambiar su estado")

    evidences = list(
        db.scalars(
            select(Evidence)
            .where(Evidence.action_id == action.id)
            .order_by(Evidence.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    try:
        check_transition(
            current,
            target,
            is_plant_coordinator=p.is_plant_coordinator(a),
            has_pending_evidence=any(ev.review_status == "pendiente" for ev in evidences),
            comment=comment,
            actor_is_responsible=own,
            actor_uploaded_any_evidence=any(ev.uploaded_by == actor.id for ev in evidences),
            evidences_enabled=enabled,
        )
    except TransitionForbidden as e:
        raise Forbidden(str(e)) from e
    except TransitionError as e:
        raise Invalid(str(e)) from e
    mark_done = is_mark_done(current, target, evidences_enabled=enabled)
    if not mark_done and (completed_on is not None or note is not None):
        raise Invalid("La fecha de cumplimiento y la nota solo se indican al marcar la acción como cumplida")
    if plan.status != PlanStatus.ACTIVO:  # después del permiso, como en `_ensure_can_edit`
        raise Conflict("Solo se cambia el estado de las acciones de un plan activo")

    dates: dict[str, date | None] = {}  # fechas de negocio (§3)
    extra: dict[str, object] = {}
    if mark_done:
        if completed_on is None:
            # Desde en revisión (acciones de antes de apagar las evidencias), por defecto la fecha de envío, si es
            # válida (un plan cuyo inicio se movió después puede dejarla antes del inicio); si no, hoy.
            sent = action.submitted_at if current == Status.EN_REVISION else None
            valid_sent = sent is not None and (plan.start_date is None or sent >= plan.start_date) and sent <= today
            completed_on = sent if valid_sent else today
        try:
            note = clean_note(note)  # después del permiso, como el resto de validaciones
            check_completion(completed_on, today=today, plan_start=plan.start_date)
        except CompletionError as e:
            raise Invalid(str(e)) from e
        dates["completed_at"] = completed_on
        extra = {"progress_pct": 100, "completion_note": note}
        if current == Status.EN_REVISION:
            _review_pending(db, actor, action, evidences, "aprobada", None)
    elif target == Status.EN_REVISION:
        dates["submitted_at"] = today
    elif (current, target) == (Status.EN_REVISION, Status.COMPLETADA):
        # Importadas ya en revisión pueden no tener fecha de envío: se usa hoy (§3, a revisar en S3).
        dates["completed_at"] = action.submitted_at or today
        _review_pending(db, actor, action, evidences, "aprobada", None)
    elif target == Status.CANCELADA:  # una evidencia pendiente no debe contar al reactivar
        if current == Status.EN_REVISION:
            dates["submitted_at"] = None
        _review_pending(db, actor, action, evidences, "rechazada", f"Acción cancelada: {comment}")
    elif current == Status.EN_REVISION:  # rechazo (-> en_progreso)
        dates["submitted_at"] = None
        _review_pending(db, actor, action, evidences, "rechazada", comment)
    elif current == Status.COMPLETADA:  # reapertura
        dates["completed_at"] = None
        dates["submitted_at"] = None
        extra = {"completion_note": None}
        if not enabled and action.progress_pct == 100:  # sin evidencias, el 100 % solo existe en completada
            extra["progress_pct"] = PROGRESS_OPEN_MAX
    changes: dict[str, object] = {**dates, **extra}
    if not still_valid:  # queda sin responsable: el coordinador la reasigna
        changes["responsible_id"] = None

    diff: dict[str, object] = {"status": [current.value, target.value]}
    for field, value in changes.items():
        if getattr(action, field) != value:
            diff[field] = [as_json(getattr(action, field)), as_json(value)]
            setattr(action, field, value)
    action.status = target
    if comment is not None:
        note_row = Comment(action_id=action.id, user_id=actor.id, body=comment)
        db.add(note_row)
        db.flush()
        diff["comentario"] = comment
        diff["comment_id"] = note_row.id
    log = audit.record(db, entity="action", entity_id=action.id, event="transition", user_id=actor.id, diff=diff)
    # Con las evidencias apagadas, `notifications` no genera avisos de revisión (por revisar, aprobada, rechazada).
    if target == Status.EN_REVISION:
        notifications.on_review_requested(db, action=action, plan=plan, evidences=evidences, actor_id=actor.id, log=log)
    elif current == Status.EN_REVISION and target in (Status.COMPLETADA, Status.EN_PROGRESO):
        notifications.on_reviewed(
            db, approved=target == Status.COMPLETADA, action=action, plan=plan, actor_id=actor.id, log=log
        )
    db.commit()
    return action

"""Avisos (docs/reglas-negocio.md §5): alta de los avisos de eventos dentro de la transacción del cambio y campana.

- `add` no hace commit: va en la transacción del cambio (ya auditado) o del job. Nunca avisa a quien hizo el
  cambio ni a quien no puede recibir (`can_receive`: inactivo, sin correo o con la invitación sin aceptar).
- La clave de los eventos lleva el id de la entrada de audit_log del cambio (reasignar A→B→A vuelve a avisar).
- "Por revisar": aprobadores para los que `workflow.available_targets` ofrece aprobar (mismas reglas que "Por
  revisar" del inicio y que `actions.capabilities`), nunca una copia de las reglas.
- Campana: cada usuario ve y marca solo los suyos (de otro → 404). El texto de la acción se calcula al leer y solo si
  el usuario todavía ve el plan (`plans.can_view`, la misma regla del detalle). Marcar como leída no se audita
  (excepción de §5.6).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.config import evidences_enabled, utcnow
from app.domain import permissions as p
from app.domain.alerts import NoticeKind, can_receive, event_dedupe_key
from app.domain.condition import Status
from app.domain.plans import OPEN_ACTION_STATUSES, PlanStatus
from app.domain.workflow import available_targets
from app.models import Action, AuditLog, Evidence, Notification, Plan, User
from app.services import plans as plans_service  # módulo (plans también importa este)
from app.services.actors import actor_of
from app.services.errors import NotFound

NOT_FOUND = "Aviso no encontrado"
MAX_LIST = 50


def recipient_ok(user: User | None) -> bool:
    return user is not None and can_receive(
        active=user.active, email=user.email, accepted=user.password_hash is not None
    )


def add(
    db: Session,
    *,
    recipient: User | None,
    kind: NoticeKind,
    dedupe_key: str,
    actor_id: int | None = None,
    action_id: int | None = None,
    plan_id: int | None = None,
    for_date: date | None = None,
    data: dict | None = None,
) -> Notification | None:
    """Sin commit. None si el destinatario es quien hizo el cambio o no puede recibir avisos."""
    if recipient is None or recipient.id == actor_id or not recipient_ok(recipient):
        return None
    n = Notification(
        user_id=recipient.id,
        kind=kind.value,
        dedupe_key=dedupe_key,
        action_id=action_id,
        plan_id=plan_id,
        for_date=for_date,
        data=data,
        created_at=utcnow(),
        email_status="pendiente",
        attempts=0,
    )
    db.add(n)
    return n


# ---------- eventos (llamados por los servicios, tras su audit.record) ----------


def _audit_id(db: Session, log: AuditLog) -> int:
    if log.id is None:
        db.flush()
    return log.id


audit_id = _audit_id  # para los avisos de otros módulos (contratistas)


def _to_responsible(db: Session, kind: NoticeKind, action: Action, plan: Plan, actor_id: int, log: AuditLog) -> None:
    if action.responsible_id is None:
        return
    add(
        db,
        recipient=db.get(User, action.responsible_id),
        kind=kind,
        dedupe_key=event_dedupe_key(action.responsible_id, kind, action.id, audit_id=_audit_id(db, log)),
        actor_id=actor_id,
        action_id=action.id,
        plan_id=plan.id,
    )


def on_assigned(db: Session, *, action: Action, plan: Plan, actor_id: int, log: AuditLog) -> None:
    """Responsable nuevo al crear o reasignar. Un plan en borrador (o cerrado) no avisa."""
    if plan.status == PlanStatus.ACTIVO:
        _to_responsible(db, NoticeKind.ASIGNADA, action, plan, actor_id, log)


def on_due_changed(db: Session, *, action: Action, plan: Plan, actor_id: int, log: AuditLog) -> None:
    if plan.status == PlanStatus.ACTIVO:
        _to_responsible(db, NoticeKind.FECHA_CAMBIADA, action, plan, actor_id, log)


def on_reviewed(db: Session, *, approved: bool, action: Action, plan: Plan, actor_id: int, log: AuditLog) -> None:
    """Aprobada o rechazada, al responsable (sin el comentario de revisión). Nada con las evidencias apagadas."""
    if not evidences_enabled():
        return
    kind = NoticeKind.APROBADA if approved else NoticeKind.RECHAZADA
    _to_responsible(db, kind, action, plan, actor_id, log)


def can_approve(user: User, action: Action, evidences: Iterable[Evidence]) -> bool:
    """Si `user` puede aprobar ahora la acción en revisión: las mismas reglas que "Por revisar" del inicio."""
    evidences = list(evidences)
    return Status.COMPLETADA in available_targets(
        Status(action.status),
        is_approver=p.is_approver(actor_of(user)),
        has_responsible=action.responsible_id is not None,
        actor_is_responsible=action.responsible_id == user.id,
        has_pending_evidence=any(ev.review_status == "pendiente" for ev in evidences),
        actor_uploaded_any_evidence=any(ev.uploaded_by == user.id for ev in evidences),
        evidences_enabled=evidences_enabled(),
    )


def active_approvers(db: Session) -> list[User]:
    """Destinatarios de "por revisar": coordinadores de planta activos. El admin actúa como aprobador (2026-12-05)
    pero es la cuenta de soporte: no recibe avisos ni correos."""
    return list(
        db.scalars(
            select(User)
            .where(User.global_role == p.GlobalRole.COORDINADOR_PLANTA, User.active.is_(True))
            .order_by(User.id)
        )
    )


def on_review_requested(
    db: Session, *, action: Action, plan: Plan, evidences: Iterable[Evidence], actor_id: int, log: AuditLog
) -> None:
    """A cada aprobador activo que puede aprobarla: nunca al responsable ni a quien subió una evidencia suya. Nada con
    las evidencias apagadas."""
    if not evidences_enabled():
        return
    evidences = list(evidences)
    audit_id = _audit_id(db, log)
    for user in active_approvers(db):
        if plans_service.can_view(user, plan) and can_approve(user, action, evidences):
            add(
                db,
                recipient=user,
                kind=NoticeKind.POR_REVISAR,
                dedupe_key=event_dedupe_key(user.id, NoticeKind.POR_REVISAR, action.id, audit_id=audit_id),
                actor_id=actor_id,
                action_id=action.id,
                plan_id=plan.id,
            )


def on_plan_activated(db: Session, *, plan: Plan, actor_id: int, log: AuditLog) -> None:
    """Plan que pasa a activo (o se importa activo): un solo aviso por responsable con sus acciones abiertas."""
    by_user: dict[int, list[int]] = {}
    for action_id, user_id in db.execute(
        select(Action.id, Action.responsible_id)
        .where(
            Action.plan_id == plan.id,
            Action.responsible_id.is_not(None),
            Action.status.in_(OPEN_ACTION_STATUSES),
        )
        .order_by(Action.seq)
    ):
        by_user.setdefault(user_id, []).append(action_id)
    audit_id = _audit_id(db, log)
    for user_id, action_ids in by_user.items():
        add(
            db,
            recipient=db.get(User, user_id),
            kind=NoticeKind.ASIGNADAS_PLAN,
            dedupe_key=event_dedupe_key(user_id, NoticeKind.ASIGNADAS_PLAN, plan.id, audit_id=audit_id),
            actor_id=actor_id,
            plan_id=plan.id,
            data={"acciones": action_ids},
        )


def on_actions_rescheduled(
    db: Session, *, plan: Plan, actions: Iterable[Action], due_date: date, actor_id: int, log: AuditLog
) -> None:
    """Reprogramar en bloque (2026-12-05): un solo aviso por responsable con sus acciones reprogramadas, no uno por
    acción. Sin el motivo (queda en audit_log). Un plan en borrador no avisa, como el cambio de fecha individual."""
    if plan.status != PlanStatus.ACTIVO:
        return
    by_user: dict[int, list[int]] = {}
    for action in actions:
        if action.responsible_id is not None:
            by_user.setdefault(action.responsible_id, []).append(action.id)
    audit_id = _audit_id(db, log)
    for user_id, action_ids in by_user.items():
        add(
            db,
            recipient=db.get(User, user_id),
            kind=NoticeKind.FECHAS_CAMBIADAS,
            dedupe_key=event_dedupe_key(user_id, NoticeKind.FECHAS_CAMBIADAS, plan.id, audit_id=audit_id),
            actor_id=actor_id,
            plan_id=plan.id,
            data={"acciones": action_ids, "due_date": due_date.isoformat()},
        )


# ---------- campana ----------


@dataclass(frozen=True)
class BellItem:
    notification: Notification
    visible: bool  # si el usuario todavía ve el plan: si no, sin textos ni títulos ("Acción no disponible")
    action_text: str | None


def link(n: Notification) -> str:
    """Ruta de la web a la que lleva el aviso."""
    if n.action_id is not None and n.plan_id is not None:
        return f"/planes/{n.plan_id}?accion={n.action_id}"
    if n.plan_id is not None:
        return f"/planes/{n.plan_id}"
    kind = n.kind
    if kind == NoticeKind.CONTRATISTAS_POR_REVISAR:
        return "/contratistas/revisar"
    if kind in (
        NoticeKind.CONTRATISTA_RECHAZADO,
        NoticeKind.CONTRATO_POR_VENCER,
        NoticeKind.CONTRATO_VENCE_HOY,
        NoticeKind.DOCUMENTO_POR_VENCER,
    ):
        return f"/contratistas/{int((n.data or {}).get('contratista_id') or 0)}"
    return "/indicadores"  # resúmenes


def list_mine(db: Session, user: User, *, limit: int = 20) -> list[BellItem]:
    limit = max(1, min(limit, MAX_LIST))
    rows = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .options(
            joinedload(Notification.plan).joinedload(Plan.department),
            joinedload(Notification.action),
        )
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    ).all()
    out = []
    for n in rows:
        visible = n.plan is None or plans_service.can_view(user, n.plan)
        text = n.action.action_text if visible and n.action is not None else None
        out.append(BellItem(notification=n, visible=visible, action_text=text))
    return out


def unread_count(db: Session, user: User) -> int:
    return db.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    )


def mark_read(db: Session, user: User, notification_id: int) -> None:
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise NotFound(NOT_FOUND)
    if n.read_at is None:
        n.read_at = utcnow()
        db.commit()


def mark_all_read(db: Session, user: User) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    db.commit()
    return result.rowcount

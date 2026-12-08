"""Estado del correo para la alerta del admin y los Aprobadores (reglas-negocio §5.4). Solo lee `notifications` y
`alert_runs`; no escribe."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain import permissions as p
from app.domain.mail_health import MailAlert, mail_alert, run_went_wrong
from app.models import AlertRun, Notification, User
from app.services.actors import actor_of
from app.services.errors import Forbidden


def can_view(user: User) -> bool:
    return p.can_view_mail_health(actor_of(user))


def status(db: Session, actor: User, *, now: datetime) -> MailAlert | None:
    if not can_view(actor):
        raise Forbidden("Solo el admin y los Aprobadores ven el estado del correo")
    pending, oldest = db.execute(
        select(func.count(Notification.id), func.min(Notification.created_at)).where(
            Notification.email_status == "pendiente"
        )
    ).one()
    last = db.scalar(select(AlertRun).where(AlertRun.finished_at.is_not(None)).order_by(AlertRun.id.desc()).limit(1))
    return mail_alert(
        oldest_pending_at=oldest,
        pending=pending,
        last_run_stopped=last is not None
        and run_went_wrong(stopped_code=last.stopped_code, sent=last.sent, failed=last.failed),
        now=now,
    )


def plant_local(utc: datetime, tz: ZoneInfo) -> datetime:
    """Marca UTC sin tzinfo → hora de la planta (solo para mostrar)."""
    return utc.replace(tzinfo=UTC).astimezone(tz)

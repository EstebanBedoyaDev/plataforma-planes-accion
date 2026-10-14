"""Único punto que escribe en audit_log. No hace commit: va en la misma transacción que el cambio auditado.

`diff` nunca lleva contraseñas, hashes, tokens ni datos de salud/maternidad.
"""

from sqlalchemy.orm import Session

from app.config import utcnow
from app.models import AuditLog


def record(
    db: Session, *, entity: str, entity_id: int, event: str, user_id: int | None, diff: dict | None = None
) -> AuditLog:
    log = AuditLog(entity=entity, entity_id=entity_id, event=event, user_id=user_id, diff=diff, at=utcnow())
    db.add(log)
    return log

"""Invitaciones: enlace personal de un solo uso (72 h) para que un usuario nuevo cree su contraseña.

- En BD solo el sha256 del token (256 bits aleatorios: no hace falta un hash lento). El token se devuelve una
  vez a quien crea al usuario, para copiarlo; el envío por correo llega en S6.
- El enlace lleva el token en el fragmento (`#`): el navegador no lo envía, así no queda en logs de servidor.
- Emitir una invitación revoca las anteriores sin usar; desactivar al usuario también.
- Cualquier fallo al aceptar da el mismo error: no revela si el token existió, venció o ya se usó.
"""

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings, utcnow
from app.models import User, UserInvitation
from app.security import MAX_PASSWORD_LEN, MIN_PASSWORD_LEN, hash_password
from app.services import audit
from app.services.errors import Invalid, ServiceError
from app.services.sessions import revoke_all_sessions

INVITATION_HOURS = 72
INVALID_INVITATION = "El enlace de invitación no es válido o ya venció"


class InvalidInvitation(ServiceError):
    def __init__(self) -> None:
        super().__init__(INVALID_INVITATION)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def link(token: str) -> str:
    return f"{get_settings().public_url}/invitacion#{token}"


def revoke_pending(db: Session, user_id: int, now: datetime) -> int:
    """Revoca las invitaciones sin usar del usuario. Sin commit."""
    pending = db.scalars(
        select(UserInvitation).where(
            UserInvitation.user_id == user_id, UserInvitation.used_at.is_(None), UserInvitation.revoked_at.is_(None)
        )
    ).all()
    for inv in pending:
        inv.revoked_at = now
    return len(pending)


def issue(db: Session, user: User, *, actor_id: int | None, now: datetime | None = None) -> tuple[str, datetime]:
    """Nueva invitación (revoca las anteriores). Devuelve (token, vence en UTC). Sin commit; el token nunca va
    al diff de audit_log."""
    now = now or utcnow()
    revoke_pending(db, user.id, now)
    token = secrets.token_urlsafe(32)
    inv = UserInvitation(
        user_id=user.id,
        token_hash=_hash(token),
        created_by=actor_id,
        created_at=now,
        expires_at=now + timedelta(hours=INVITATION_HOURS),
    )
    db.add(inv)
    db.flush()
    audit.record(
        db,
        entity="user_invitation",
        entity_id=inv.id,
        event="create",
        user_id=actor_id,
        diff={"user_id": user.id, "vence": inv.expires_at.isoformat()},
    )
    return token, inv.expires_at


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise Invalid(f"La contraseña debe tener al menos {MIN_PASSWORD_LEN} caracteres")
    if len(password) > MAX_PASSWORD_LEN:
        raise Invalid(f"La contraseña no puede superar {MAX_PASSWORD_LEN} caracteres")


def accept(db: Session, token: str, password: str, now: datetime | None = None) -> User:
    """Crea la contraseña del invitado y consume el enlace. Con commit.

    Una contraseña inválida no consume el enlace. Bloqueo de fila sobre la invitación y el usuario: dos
    aceptaciones simultáneas del mismo enlace no fijan dos contraseñas.
    """
    validate_password(password)
    now = now or utcnow()
    inv = db.scalar(select(UserInvitation).where(UserInvitation.token_hash == _hash(token)).with_for_update())
    if inv is None or inv.used_at is not None or inv.revoked_at is not None or inv.expires_at <= now:
        raise InvalidInvitation
    user = db.scalar(select(User).where(User.id == inv.user_id).with_for_update())
    if user is None or not user.active or user.password_hash is not None:
        raise InvalidInvitation
    user.password_hash = hash_password(password)
    inv.used_at = now
    audit.record(db, entity="user_invitation", entity_id=inv.id, event="invitation_accepted", user_id=user.id)
    audit.record(db, entity="user", entity_id=user.id, event="password_change", user_id=user.id)
    revoke_all_sessions(db, user.id, actor_id=user.id, motivo="invitacion", now=now)
    db.commit()
    return user

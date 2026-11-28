"""Sesiones de login revocables en el servidor (tabla user_sessions; su id es el `jti` del JWT).

- Logout revoca solo la sesión de ese dispositivo.
- Desactivar un usuario o cambiar su contraseña revoca todas sus sesiones (`revoke_all_sessions`).
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings, utcnow
from app.models import User, UserSession
from app.services import audit


def start_session(db: Session, user: User, now: datetime) -> UserSession:
    """Crea la sesión del login. Sin commit: va en la transacción del intento correcto."""
    session = UserSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        created_at=now,
        expires_at=now + timedelta(hours=get_settings().session_hours),
    )
    db.add(session)
    db.flush()
    return session


def is_valid(session: UserSession | None, user_id: int, now: datetime) -> bool:
    return (
        session is not None
        and session.user_id == user_id
        and session.revoked_at is None
        and session.expires_at > now
        and session.user.active
    )


def revoke_session(db: Session, session: UserSession, now: datetime | None = None) -> None:
    """Logout: revoca esta sesión (los otros dispositivos siguen activos) y lo audita. Hace commit."""
    session.revoked_at = now or utcnow()
    user_id = session.user_id
    audit.record(db, entity="user", entity_id=user_id, event="logout", user_id=user_id, diff={"sesion": session.id})
    db.commit()


def revoke_all_sessions(
    db: Session,
    user_id: int,
    *,
    actor_id: int | None,
    motivo: str,
    now: datetime | None = None,
    except_session_id: str | None = None,
) -> int:
    """Revoca todas las sesiones vigentes del usuario y lo audita. Sin commit: va en la transacción del cambio
    que la provoca (desactivación, cambio de contraseña). Devuelve cuántas revocó.

    `except_session_id`: la sesión que se conserva (cambiar la propia contraseña desde este dispositivo)."""
    now = now or utcnow()
    query = select(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None), UserSession.expires_at > now
    )
    if except_session_id is not None:
        query = query.where(UserSession.id != except_session_id)
    # Lectura con bloqueo: ve las sesiones confirmadas aunque la instantánea sea anterior
    active = db.scalars(query.with_for_update()).all()
    for session in active:
        session.revoked_at = now
    audit.record(
        db,
        entity="user",
        entity_id=user_id,
        event="sessions_revoked",
        user_id=actor_id,
        diff={"sesiones": len(active), "motivo": motivo},
    )
    return len(active)

"""Login, bloqueo por intentos fallidos (email+IP) y alta de usuarios. Todo intento queda en audit_log.

El email y la IP viven solo en login_attempts (purga a 90 días); audit_log guarda el id del intento y el motivo,
así el dato personal no queda para siempre en la bitácora.
"""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings, utcnow
from app.models import LoginAttempt, User
from app.security import burn_password_check, hash_password, verify_password
from app.services import audit

MAX_EMAIL_LEN = 190  # users.email / login_attempts.email


class InvalidCredentials(Exception):
    """Email inexistente, contraseña errada, usuario inactivo o sin contraseña: la respuesta es la misma."""


class TooManyAttempts(Exception):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()[:MAX_EMAIL_LEN]


def _is_locked(db: Session, email: str, ip: str, now: datetime) -> bool:
    """≥ N intentos fallidos en la ventana, contados después del último login correcto de ese email+IP."""
    s = get_settings()
    window_start = now - timedelta(minutes=s.login_window_minutes)
    same = (LoginAttempt.email == email, LoginAttempt.ip == ip, LoginAttempt.at > window_start)
    last_ok = db.scalar(select(func.max(LoginAttempt.id)).where(*same, LoginAttempt.outcome == "ok")) or 0
    failures = db.scalar(
        select(func.count()).where(*same, LoginAttempt.outcome == "fallido", LoginAttempt.id > last_ok)
    )
    return failures >= s.login_max_attempts


def _record_attempt(db: Session, email: str, ip: str, outcome: str, now: datetime) -> LoginAttempt:
    attempt = LoginAttempt(email=email, ip=ip, outcome=outcome, at=now)
    db.add(attempt)
    db.flush()
    return attempt


def authenticate(db: Session, email: str, password: str, ip: str, now: datetime | None = None) -> User:
    """Devuelve el usuario si las credenciales son válidas. Registra el intento y lo audita (con commit)."""
    now = now or utcnow()
    email = normalize_email(email)
    user = db.scalar(select(User).where(User.email == email))
    user_id = user.id if user else None

    if _is_locked(db, email, ip, now):
        attempt = _record_attempt(db, email, ip, "bloqueado", now)
        audit.record(
            db,
            entity="login_attempt",
            entity_id=attempt.id,
            event="login_blocked",
            user_id=user_id,
            diff={"motivo": "bloqueado"},
        )
        db.commit()
        raise TooManyAttempts

    if user is None or user.password_hash is None:
        burn_password_check(password)
        reason = "credenciales"
    elif not verify_password(password, user.password_hash):
        reason = "credenciales"
    elif not user.active:
        reason = "inactivo"
    else:
        attempt = _record_attempt(db, email, ip, "ok", now)
        audit.record(db, entity="user", entity_id=user.id, event="login", user_id=user.id, diff={"intento": attempt.id})
        db.commit()
        return user

    attempt = _record_attempt(db, email, ip, "fallido", now)
    audit.record(
        db,
        entity="login_attempt",
        entity_id=attempt.id,
        event="login_failed",
        user_id=user_id,
        diff={"motivo": reason},
    )
    db.commit()
    raise InvalidCredentials


def record_logout(db: Session, user: User) -> None:
    audit.record(db, entity="user", entity_id=user.id, event="logout", user_id=user.id)
    db.commit()


class EmailAlreadyExists(Exception):
    pass


def create_user(
    db: Session, *, email: str, full_name: str, password: str, global_role: str, actor_id: int | None
) -> User:
    """Crea un usuario activo. `actor_id` None = creado desde consola (make create-admin)."""
    email = normalize_email(email)
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise EmailAlreadyExists(email)
    user = User(
        email=email, full_name=full_name.strip(), password_hash=hash_password(password), global_role=global_role
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as e:  # otro proceso lo creó entre el SELECT y el INSERT
        db.rollback()
        raise EmailAlreadyExists(email) from e
    audit.record(
        db,
        entity="user",
        entity_id=user.id,
        event="create",
        user_id=actor_id,
        diff={"email": [None, user.email], "full_name": [None, user.full_name], "global_role": [None, global_role]},
    )
    db.commit()
    return user

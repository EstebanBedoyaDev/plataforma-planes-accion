"""Login, bloqueo por intentos fallidos (email+IP y por IP), alta por consola y cambio de contraseña.
Todo intento queda en audit_log. La gestión de usuarios (alta por invitación, roles) está en app/services/users.py.

El email y la IP viven solo en login_attempts (purga a 90 días); audit_log guarda el id del intento y el motivo,
así el dato personal no queda para siempre en la bitácora.

Atomicidad del bloqueo: cada intento empieza tomando un cerrojo de fila (login_locks) con un upsert, antes de
cualquier lectura, y lo suelta en el commit. Los intentos de una misma IP se serializan, así que contar fallos,
verificar la contraseña y registrar el intento no se intercalan con otra petición (ver docs/reglas-negocio.md §8).
"""

import hashlib
import hmac
import re
from datetime import datetime, timedelta

from sqlalchemy import Executable, func, select, text
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.client_ip import in_networks
from app.config import get_settings, utcnow
from app.models import LoginAttempt, LoginLock, User, UserSession
from app.security import burn_password_check, hash_password, verify_password
from app.services import audit
from app.services.errors import Invalid
from app.services.invitations import validate_password
from app.services.sessions import is_valid, revoke_all_sessions, start_session

MYSQL_LOCK_ERRORS = {1205, 1213}  # lock wait timeout, deadlock
# Espera máxima por el cerrojo (MySQL usa 50 s): cada petición en cola ocupa una conexión del pool, así una ráfaga
# desde una IP no deja sin conexiones al resto de la API. Al agotarse → 429.
LOCK_WAIT_SECONDS = 5

MAX_EMAIL_LEN = 190  # users.email / login_attempts.email
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class InvalidCredentials(Exception):
    """Email inexistente, contraseña errada, usuario inactivo o sin contraseña: la respuesta es la misma."""


class TooManyAttempts(Exception):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()[:MAX_EMAIL_LEN]


def _ip_limit_applies(ip: str) -> bool:
    """Las redes de la planta (NAT: muchos usuarios, una IP) no tienen tope por IP, solo por correo+IP."""
    return not in_networks(ip, get_settings().login_trusted_networks)


def _lock_key(email: str, ip: str) -> str:
    """Clave del cerrojo: la IP (cubre los dos topes) o IP+correo si la IP no tiene tope propio, para no
    serializar los logins de toda la planta. HMAC: login_locks no guarda la IP legible."""
    material = f"ip:{ip}" if _ip_limit_applies(ip) else f"ip:{ip}|email:{email}"
    # Subclave propia: SECRET_KEY firma los JWT; aquí solo se usa derivada para otro fin.
    subkey = hmac.new(get_settings().jwt_key.encode(), b"login_locks", hashlib.sha256).digest()
    return hmac.new(subkey, material.encode(), hashlib.sha256).hexdigest()


def _lock_statement(db: Session, key: str, now: datetime) -> Executable:
    if db.get_bind().dialect.name == "mysql":
        # Variable de sesión: queda en la conexión del pool; 5 s también es razonable para el resto de la API.
        db.execute(text(f"SET SESSION innodb_lock_wait_timeout = {LOCK_WAIT_SECONDS}"))
        return mysql_insert(LoginLock).values(key=key, at=now).on_duplicate_key_update(at=now)
    # SQLite (tests): un solo escritor a la vez, el upsert basta para ejercitar el mismo camino
    return (
        sqlite_insert(LoginLock).values(key=key, at=now).on_conflict_do_update(index_elements=["key"], set_={"at": now})
    )


def _acquire_lock(db: Session, email: str, ip: str, now: datetime) -> None:
    """Upsert sobre login_locks: InnoDB bloquea la fila en exclusiva (también si ya existía) hasta el commit.

    Debe ser lo primero de la transacción: en REPEATABLE READ la instantánea se fija en la primera lectura, que
    así ocurre ya con el cerrojo tomado y ve todos los intentos confirmados antes. Si la espera se agota, el
    intento se registra como bloqueado (motivo `espera_cerrojo`) en una transacción nueva y se responde 429.
    """
    try:
        db.execute(_lock_statement(db, _lock_key(email, ip), now))
    except OperationalError as e:
        db.rollback()
        if getattr(e.orig, "args", (None,))[0] not in MYSQL_LOCK_ERRORS:
            raise
        attempt = _record_attempt(db, email, ip, "bloqueado", now)
        user_id = db.scalar(select(User.id).where(User.email == email))
        audit.record(
            db,
            entity="login_attempt",
            entity_id=attempt.id,
            event="login_blocked",
            user_id=user_id,
            diff={"motivo": "espera_cerrojo"},
        )
        db.commit()
        raise TooManyAttempts from e  # falla cerrado


def _lock_reason(db: Session, email: str, ip: str, now: datetime) -> str | None:
    """Motivo del bloqueo, o None. Solo cuentan los `fallido` dentro de la ventana:
    - correo+IP: ≥ LOGIN_MAX_ATTEMPTS después del último login correcto de ese correo+IP;
    - IP: ≥ LOGIN_MAX_ATTEMPTS_PER_IP sin importar el correo (un login correcto no lo reinicia), salvo redes de
      confianza (LOGIN_TRUSTED_NETWORKS)."""
    s = get_settings()
    window_start = now - timedelta(minutes=s.login_window_minutes)
    same = (LoginAttempt.email == email, LoginAttempt.ip == ip, LoginAttempt.at > window_start)
    last_ok = db.scalar(select(func.max(LoginAttempt.id)).where(*same, LoginAttempt.outcome == "ok")) or 0
    failures = db.scalar(
        select(func.count()).where(*same, LoginAttempt.outcome == "fallido", LoginAttempt.id > last_ok)
    )
    if failures >= s.login_max_attempts:
        return "bloqueado"
    if _ip_limit_applies(ip):
        ip_failures = db.scalar(
            select(func.count()).where(
                LoginAttempt.ip == ip, LoginAttempt.at > window_start, LoginAttempt.outcome == "fallido"
            )
        )
        if ip_failures >= s.login_max_attempts_per_ip:
            return "bloqueado_ip"
    return None


def _record_attempt(db: Session, email: str, ip: str, outcome: str, now: datetime) -> LoginAttempt:
    attempt = LoginAttempt(email=email, ip=ip, outcome=outcome, at=now)
    db.add(attempt)
    db.flush()
    return attempt


def _still_valid(db: Session, user: User) -> bool:
    """Relee el usuario con bloqueo de fila: si `set_password` o `users.deactivate` confirmaron mientras se verificaba
    la contraseña, no se crea una sesión que su `revoke_all_sessions` ya no vería."""
    row = db.execute(select(User.password_hash, User.active).where(User.id == user.id).with_for_update()).one()
    return row.password_hash == user.password_hash and row.active


def _lock_user_row(db: Session, user: User) -> None:
    """Serializa con `_still_valid` de un login en curso (ver arriba)."""
    db.execute(select(User.id).where(User.id == user.id).with_for_update())


def authenticate(
    db: Session, email: str, password: str, ip: str, now: datetime | None = None
) -> tuple[User, UserSession]:
    """Usuario y sesión nueva si las credenciales son válidas. Registra el intento y lo audita (con commit).

    `db` debe llegar sin transacción abierta (el cerrojo tiene que ser lo primero que se ejecuta).
    """
    if db.in_transaction():
        raise RuntimeError("authenticate requiere una sesión sin transacción abierta (atomicidad del bloqueo)")
    now = now or utcnow()
    email = normalize_email(email)
    _acquire_lock(db, email, ip, now)
    user = db.scalar(select(User).where(User.email == email))
    user_id = user.id if user else None

    reason = _lock_reason(db, email, ip, now)
    if reason is not None:
        attempt = _record_attempt(db, email, ip, "bloqueado", now)
        audit.record(
            db,
            entity="login_attempt",
            entity_id=attempt.id,
            event="login_blocked",
            user_id=user_id,
            diff={"motivo": reason},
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
    elif not _still_valid(db, user):
        reason = "credenciales"  # cambio de contraseña o desactivación confirmados durante la verificación
    else:
        attempt = _record_attempt(db, email, ip, "ok", now)
        session = start_session(db, user, now)
        audit.record(
            db,
            entity="user",
            entity_id=user.id,
            event="login",
            user_id=user.id,
            diff={"intento": attempt.id, "sesion": session.id},
        )
        db.commit()
        return user, session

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


WRONG_CURRENT_PASSWORD = "La contraseña actual no es correcta"


class SessionGone(Exception):
    """La sesión o el usuario dejaron de valer mientras se cambiaba la contraseña: 401 sin escribir nada."""


SAME_PASSWORD = "La nueva contraseña debe ser distinta de la actual"


def change_own_password(
    db: Session,
    *,
    user_id: int,
    email: str,
    session_id: str,
    current: str,
    new: str,
    ip: str,
    now: datetime | None = None,
) -> None:
    """«Cambiar mi contraseña» (reglas-negocio §8). Con commit.

    La contraseña actual se comprueba con el mismo cerrojo y conteo que el login: un fallo es un intento `fallido`
    de ese correo + IP y al quinto responde 429. Así una sesión robada no sirve para adivinar la contraseña. Se
    conserva la sesión desde la que se cambia y se revocan las demás. `email` llega como texto: se lee antes del
    rollback que deja la transacción limpia para que el cerrojo sea lo primero (como en `authenticate`).
    """
    validate_password(new)
    db.rollback()  # current_user ya leyó; no hay nada escrito. El cerrojo debe abrir la transacción
    now = now or utcnow()
    _acquire_lock(db, email, ip, now)
    reason = _lock_reason(db, email, ip, now)
    if reason is not None:
        attempt = _record_attempt(db, email, ip, "bloqueado", now)
        audit.record(
            db,
            entity="login_attempt",
            entity_id=attempt.id,
            event="login_blocked",
            user_id=user_id,
            diff={"motivo": reason},
        )
        db.commit()
        raise TooManyAttempts

    # Verificación y hash nuevo SIN bloquear la fila del usuario (dos argon2 lentos), como `authenticate`; el
    # cerrojo de login_locks ya serializa los intentos de este correo + IP.
    user = db.scalar(select(User).where(User.id == user_id).execution_options(populate_existing=True))
    if user is None or user.password_hash is None or not verify_password(current, user.password_hash):
        attempt = _record_attempt(db, email, ip, "fallido", now)
        audit.record(
            db,
            entity="login_attempt",
            entity_id=attempt.id,
            event="login_failed",
            user_id=user_id,
            diff={"motivo": "contrasena_actual"},
        )
        db.commit()
        raise Invalid(WRONG_CURRENT_PASSWORD)
    if new == current:
        db.rollback()
        raise Invalid(SAME_PASSWORD)
    verified_hash = user.password_hash
    new_hash = hash_password(new)

    # Ahora sí, con bloqueo: si entre current_user y aquí cambió la contraseña, se desactivó o se cerró esta sesión,
    # no se escribe nada (401). Serializa con `_still_valid` de un login en curso y con `users.reset_password`.
    row = db.execute(select(User.password_hash, User.active).where(User.id == user_id).with_for_update()).one_or_none()
    this_session = db.scalar(select(UserSession).where(UserSession.id == session_id).with_for_update())
    if row is None or row.password_hash != verified_hash or not row.active or not is_valid(this_session, user_id, now):
        db.rollback()
        raise SessionGone

    _record_attempt(db, email, ip, "ok", now)  # como un login correcto: reinicia el conteo de ese correo + IP
    user.password_hash = new_hash
    audit.record(
        db, entity="user", entity_id=user.id, event="password_change", user_id=user.id, diff={"origen": "propio"}
    )
    revoke_all_sessions(
        db, user.id, actor_id=user.id, motivo="cambio_contrasena_propio", now=now, except_session_id=session_id
    )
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


def set_password(db: Session, user: User, password: str, *, actor_id: int | None) -> None:
    """Cambia la contraseña y revoca todas las sesiones del usuario (misma transacción). Sin hash en el diff."""
    _lock_user_row(db, user)
    user.password_hash = hash_password(password)
    audit.record(db, entity="user", entity_id=user.id, event="password_change", user_id=actor_id)
    revoke_all_sessions(db, user.id, actor_id=actor_id, motivo="cambio_contrasena")
    db.commit()

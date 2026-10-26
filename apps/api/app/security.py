"""Contraseñas (argon2), token de sesión (JWT HS256) y cookie de sesión.

Nunca registrar contraseñas, hashes ni tokens en logs ni en audit_log.
"""

import secrets
from datetime import UTC, datetime
from functools import lru_cache

import jwt
from fastapi import Response
from pwdlib import PasswordHash

from app.config import get_settings, utcnow

ALGORITHM = "HS256"
MIN_PASSWORD_LEN = 12
MAX_PASSWORD_LEN = 1024  # tope: argon2 sobre textos enormes es un DoS
_hasher = PasswordHash.recommended()  # argon2id


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _hasher.verify(password, password_hash)


@lru_cache
def _dummy_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


def burn_password_check(password: str) -> None:
    """Verifica contra un hash ficticio: email inexistente tarda lo mismo que contraseña errada."""
    _hasher.verify(password, _dummy_hash())


def create_token(user_id: int, session_id: str, expires_at: datetime) -> str:
    """JWT de la sesión `session_id` (jti). `expires_at` en UTC sin zona, como user_sessions.expires_at."""
    payload = {
        "sub": str(user_id),
        "jti": session_id,
        "iat": utcnow().replace(tzinfo=UTC),  # JWT necesita datetime con zona
        "exp": expires_at.replace(tzinfo=UTC),
    }
    return jwt.encode(payload, get_settings().jwt_key, algorithm=ALGORITHM)


def decode_token(token: str) -> tuple[int, str] | None:
    """(id del usuario, id de sesión) si la firma es válida y no ha expirado; None en cualquier otro caso.

    Que la sesión exista y no esté revocada lo comprueba `app.deps` contra user_sessions.
    """
    try:
        payload = jwt.decode(
            token, get_settings().jwt_key, algorithms=[ALGORITHM], options={"require": ["exp", "iat", "sub", "jti"]}
        )
        session_id = payload["jti"]
        if not isinstance(session_id, str):
            return None
        return int(payload["sub"]), session_id
    except (jwt.InvalidTokenError, ValueError):
        return None


def _cookie_opts() -> dict:
    s = get_settings()
    return {"httponly": True, "samesite": "lax", "secure": s.env == "production", "path": "/"}


def set_session_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(s.cookie_name, token, max_age=s.session_hours * 3600, **_cookie_opts())


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(get_settings().cookie_name, **_cookie_opts())

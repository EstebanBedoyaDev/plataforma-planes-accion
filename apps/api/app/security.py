"""Contraseñas (argon2), token de sesión (JWT HS256) y cookie de sesión.

Nunca registrar contraseñas, hashes ni tokens en logs ni en audit_log.
"""

import secrets
from datetime import UTC, timedelta
from functools import lru_cache

import jwt
from fastapi import Response
from pwdlib import PasswordHash

from app.config import get_settings, utcnow

ALGORITHM = "HS256"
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


def create_token(user_id: int) -> str:
    s = get_settings()
    now = utcnow().replace(tzinfo=UTC)  # JWT necesita datetime con zona
    payload = {"sub": str(user_id), "iat": now, "exp": now + timedelta(hours=s.session_hours)}
    return jwt.encode(payload, s.jwt_key, algorithm=ALGORITHM)


def decode_token(token: str) -> int | None:
    """Id del usuario si el token es válido y no ha expirado; None en cualquier otro caso."""
    try:
        payload = jwt.decode(
            token, get_settings().jwt_key, algorithms=[ALGORITHM], options={"require": ["exp", "iat", "sub"]}
        )
        return int(payload["sub"])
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

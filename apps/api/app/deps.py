"""Dependencias de FastAPI reutilizables. Toda ruta protegida usa `Depends(current_user)`."""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.security import decode_token

SESSION_INVALID = "Sesión no válida o expirada"


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Usuario activo de la cookie de sesión, o None si no hay sesión válida."""
    token = request.cookies.get(get_settings().cookie_name)
    user_id = decode_token(token) if token else None
    if user_id is None:
        return None
    user = db.get(User, user_id)
    return user if user is not None and user.active else None


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_INVALID)
    return user

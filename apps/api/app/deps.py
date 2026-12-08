"""Dependencias de FastAPI reutilizables. Toda ruta protegida usa `Depends(current_user)`.

"Hoy en la planta" llega a los routers con `Depends(plant_today_dep)` (los tests lo fijan con
`dependency_overrides`); nunca llamar a `plant_today()` dentro de un router o servicio.
"""

from datetime import date, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings, plant_today, utcnow
from app.db import get_db
from app.models import User, UserSession
from app.security import decode_token
from app.services.sessions import is_valid

SESSION_INVALID = "Sesión no válida o expirada"


def optional_session(request: Request, db: Session = Depends(get_db)) -> UserSession | None:
    """Sesión de la cookie si el JWT es válido y en user_sessions existe, es de ese usuario, no está revocada ni
    vencida y el usuario está activo; None en cualquier otro caso."""
    token = request.cookies.get(get_settings().cookie_name)
    claims = decode_token(token) if token else None
    if claims is None:
        return None
    user_id, session_id = claims
    session = db.get(UserSession, session_id)
    return session if is_valid(session, user_id, utcnow()) else None


def optional_user(session: UserSession | None = Depends(optional_session)) -> User | None:
    return session.user if session is not None else None


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_INVALID)
    return user


def utcnow_dep() -> datetime:
    """Marca de tiempo UTC sin tzinfo (`utcnow`); los tests la fijan con `dependency_overrides`."""
    return utcnow()


def plant_today_dep() -> date:
    """Hoy en la zona horaria de la planta (`PLANT_TZ`)."""
    return plant_today()

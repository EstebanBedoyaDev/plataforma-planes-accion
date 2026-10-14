from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, optional_user
from app.models import User
from app.security import clear_session_cookie, create_token, set_session_cookie
from app.services import auth as auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

INVALID_CREDENTIALS = "Correo o contraseña incorrectos"
TOO_MANY_ATTEMPTS = "Demasiados intentos fallidos. Intenta de nuevo más tarde."


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=1024)  # tope: argon2 sobre textos enormes es un DoS


class DepartmentRoleOut(BaseModel):
    id: int
    codigo: str
    nombre: str
    rol: str


class MeOut(BaseModel):
    id: int
    nombre: str
    email: str | None
    rol_global: str
    departamentos: list[DepartmentRoleOut]

    @classmethod
    def of(cls, user: User) -> "MeOut":
        return cls(
            id=user.id,
            nombre=user.full_name,
            email=user.email,
            rol_global=user.global_role,
            departamentos=[
                DepartmentRoleOut(id=m.department.id, codigo=m.department.code, nombre=m.department.name, rol=m.role)
                for m in sorted(user.memberships, key=lambda m: m.department.code)
            ],
        )


def _client_ip(request: Request) -> str:
    # Detrás de un proxy inverso habrá que confiar en X-Forwarded-For (pendiente del sprint de despliegue).
    return request.client.host if request.client else "desconocida"


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> MeOut:
    try:
        user = auth_service.authenticate(db, body.email, body.password, _client_ip(request))
    except auth_service.TooManyAttempts as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY_ATTEMPTS) from e
    except auth_service.InvalidCredentials as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID_CREDENTIALS) from e
    set_session_cookie(response, create_token(user.id))
    return MeOut.of(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, user: User | None = Depends(optional_user), db: Session = Depends(get_db)) -> None:
    if user is not None:
        auth_service.record_logout(db, user)
    clear_session_cookie(response)


@router.get("/me")
def me(user: User = Depends(current_user)) -> MeOut:
    return MeOut.of(user)

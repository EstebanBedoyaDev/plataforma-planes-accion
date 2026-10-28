from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.security import MAX_PASSWORD_LEN
from app.services import invitations as service

router = APIRouter(prefix="/api/v1/invitations", tags=["invitaciones"])


class AcceptIn(BaseModel):
    # En el cuerpo, no en la URL: el token no debe quedar en logs de acceso.
    token: str = Field(max_length=200)
    # El mínimo lo valida el servicio con mensaje en español; el tope evita argon2 sobre textos enormes.
    password: str = Field(max_length=MAX_PASSWORD_LEN)


@router.post("/accept", status_code=status.HTTP_204_NO_CONTENT)
def accept(body: AcceptIn, db: Session = Depends(get_db)) -> None:
    """Pública: el invitado crea su contraseña. Después inicia sesión con /auth/login."""
    service.accept(db, body.token, body.password)

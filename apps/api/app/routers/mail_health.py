"""Estado del correo (decisión del cliente, 2026-12-08; reglas-negocio §5.4): el admin y los Aprobadores ven en la app
«Los correos no están saliendo desde <fecha>: N pendientes». Solo una fecha y un conteo, sin datos personales."""

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import current_user, utcnow_dep
from app.models import User
from app.services import mail_health as service

router = APIRouter(prefix="/api/v1/estado-correos", tags=["avisos"])


class MailHealthOut(BaseModel):
    alerta: bool
    desde: str | None  # fecha y hora de la planta del pendiente más antiguo, "AAAA-MM-DDTHH:MM"
    pendientes: int


@router.get("")
def mail_health(
    user: User = Depends(current_user), db: Session = Depends(get_db), now: datetime = Depends(utcnow_dep)
) -> MailHealthOut:
    alert = service.status(db, user, now=now)
    if alert is None:
        return MailHealthOut(alerta=False, desde=None, pendientes=0)
    local = service.plant_local(alert.since, get_settings().tz)
    return MailHealthOut(alerta=True, desde=local.strftime("%Y-%m-%dT%H:%M"), pendientes=alert.pending)

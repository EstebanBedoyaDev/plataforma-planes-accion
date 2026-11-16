"""Calendario de fechas límite (fase 6). Solo lectura; condición calculada con "hoy" de la planta, nunca guardada."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.models import User
from app.routers.actions import DepartmentRefOut, PersonOut
from app.services import calendar as service

router = APIRouter(prefix="/api/v1/calendario", tags=["calendario"])


class CalendarEntryOut(BaseModel):
    """Respuesta ligera: sin evidencias ni campos editables."""

    accion_id: int
    plan_id: int
    plan_titulo: str
    departamento: DepartmentRefOut
    seq: int
    accion: str
    fecha_limite: date
    estado: str
    condicion: str
    dias_restantes: int | None
    responsable: PersonOut | None

    @classmethod
    def of(cls, e: service.Entry) -> "CalendarEntryOut":
        a = e.action
        return cls(
            accion_id=a.id,
            plan_id=a.plan_id,
            plan_titulo=a.plan.title,
            departamento=DepartmentRefOut.of(a.plan.department),
            seq=a.seq,
            accion=a.action_text,
            fecha_limite=a.due_date,
            estado=a.status,
            condicion=e.timing.condicion.value,
            dias_restantes=e.timing.dias_restantes,
            responsable=PersonOut(id=a.responsible.id, nombre=a.responsible.full_name) if a.responsible else None,
        )


class CalendarOut(BaseModel):
    hoy_planta: date
    desde: date
    hasta: date
    entradas: list[CalendarEntryOut]


@router.get("")
def get_calendar(
    desde: date | None = Query(None),
    hasta: date | None = Query(None),
    departamento_id: int | None = Query(None),
    solo_mias: bool = Query(False),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> CalendarOut:
    """Sin `desde`/`hasta`: el mes de hoy en la planta. Con ellos: ambos, hasta 12 meses."""
    start, end = service.resolve_range(desde, hasta, today)
    rows = service.entries(
        db, user, desde=start, hasta=end, today=today, department_id=departamento_id, only_mine=solo_mias
    )
    return CalendarOut(hoy_planta=today, desde=start, hasta=end, entradas=[CalendarEntryOut.of(e) for e in rows])

"""Indicadores de cumplimiento por departamento y de planta (docs/reglas-negocio.md §4). Calculados, nunca guardados."""

from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.domain.condition import Compliance
from app.models import User
from app.routers.actions import DepartmentRefOut
from app.services import indicators as service

router = APIRouter(prefix="/api/v1/indicadores", tags=["indicadores"])


class IndicatorsOut(BaseModel):
    """Contadores sin canceladas; razones 0..1, o null cuando no hay base (nunca 0 % por falta de datos)."""

    total: int
    completadas: int
    completadas_a_tiempo: int
    exigibles: int  # fecha límite <= hoy
    exigibles_completadas: int
    vencidas: int
    por_vencer: int
    en_revision: int
    cumplimiento_a_la_fecha: float | None  # KPI principal
    avance_plan: float | None
    oportunidad: float | None

    @classmethod
    def of(cls, c: Compliance) -> "IndicatorsOut":
        return cls(
            total=c.total,
            completadas=c.completadas,
            completadas_a_tiempo=c.completadas_a_tiempo,
            exigibles=c.exigibles,
            exigibles_completadas=c.exigibles_completadas,
            vencidas=c.vencidas,
            por_vencer=c.por_vencer,
            en_revision=c.en_revision,
            cumplimiento_a_la_fecha=c.cumplimiento_a_la_fecha,
            avance_plan=c.avance_plan,
            oportunidad=c.oportunidad,
        )


class DepartmentIndicatorsOut(BaseModel):
    departamento: DepartmentRefOut
    dias_aviso: int
    planes_activos: int
    indicadores: IndicatorsOut


class PlantIndicatorsOut(BaseModel):
    hoy_planta: date
    departamentos: list[DepartmentIndicatorsOut]  # solo los que el actor puede ver
    planta: IndicatorsOut | None  # solo para quien ve todos los departamentos


@router.get("")
def get_indicators(
    user: User = Depends(current_user), db: Session = Depends(get_db), today: date = Depends(plant_today_dep)
) -> PlantIndicatorsOut:
    rows, plant = service.for_departments(db, user, today)
    return PlantIndicatorsOut(
        hoy_planta=today,
        departamentos=[
            DepartmentIndicatorsOut(
                departamento=DepartmentRefOut.of(r.department),
                dias_aviso=r.department.warn_days,
                planes_activos=r.active_plans,
                indicadores=IndicatorsOut.of(r.compliance),
            )
            for r in rows
        ],
        planta=IndicatorsOut.of(plant) if plant is not None else None,
    )

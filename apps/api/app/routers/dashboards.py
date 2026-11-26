"""Tableros (fase 8, reglas-negocio §4). Router delgado: visibilidad y agregados en app/services/dashboards.py."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.domain import dashboard as dash
from app.models import User
from app.routers.actions import DepartmentRefOut, PersonOut
from app.routers.indicators import IndicatorsOut
from app.services import dashboards as service

router = APIRouter(tags=["tableros"])

PriorityQ = Literal["alta", "media", "baja"]
ConditionQ = Literal["al_dia", "por_vencer", "vencida", "en_revision", "cumplida", "cumplida_tarde", "cancelada"]


def filters_dep(
    distrito: str | None = Query(None, max_length=100),  # un Query por parámetro: compartirlo cruza los alias
    finca: str | None = Query(None, max_length=100),
    categoria: str | None = Query(None, max_length=100),
    prioridad: PriorityQ | None = None,
    condicion: ConditionQ | None = None,
) -> dash.Filters:
    """Filtros del tablero: se aplican sobre lo que el actor ya ve (nunca amplían la visibilidad)."""
    return dash.Filters(district=distrito, farm=finca, category=categoria, priority=prioridad, condition=condicion)


class CountdownOut(BaseModel):
    fecha: date
    dias: int  # negativo = la fecha ya pasó
    urgente: bool  # faltan pocos (días <= días de aviso): la web lo destaca en rojo, con el número visible
    inicio: date | None  # inicio del plan (para "Día X de Y")
    dia: int | None  # hoy es el día X del plan (0 antes de empezar; nunca más que Y)
    total_dias: int | None  # Y: del inicio a la finalización, ambos incluidos
    transcurrido: float | None  # X / Y (0..1): barra de tiempo transcurrido

    @classmethod
    def of(cls, c: dash.Countdown | None) -> "CountdownOut | None":
        if c is None:
            return None
        return cls(
            fecha=c.target,
            dias=c.days,
            urgente=c.urgent,
            inicio=c.start,
            dia=c.day,
            total_dias=c.total_days,
            transcurrido=c.elapsed,
        )


class GroupOut(BaseModel):
    valor: str | None  # null = sin dato
    total: int
    completadas: int
    avance: float | None  # completadas / total (0..1)


class WeekOut(BaseModel):
    semana: date  # lunes
    planeadas: int  # acumuladas, por fecha límite original
    cumplidas: int | None  # acumuladas; null en semanas futuras


class OptionsOut(BaseModel):
    distritos: list[str]
    fincas: list[str]
    categorias: list[str]


class SummaryOut(BaseModel):
    por_estado: dict[str, int]
    por_condicion: dict[str, int]
    indicadores: IndicatorsOut
    por_prioridad: list[GroupOut]
    por_categoria: list[GroupOut]
    por_distrito: list[GroupOut]
    por_finca: list[GroupOut]
    serie_semanal: list[WeekOut]

    @classmethod
    def of(cls, s: dash.Summary) -> "SummaryOut":
        def groups(field: str) -> list[GroupOut]:
            return [
                GroupOut(valor=g.value, total=g.total, completadas=g.completadas, avance=g.avance)
                for g in s.groups[field]
            ]

        return cls(
            por_estado=s.by_status,
            por_condicion=s.by_condition,
            indicadores=IndicatorsOut.of(s.compliance),
            por_prioridad=groups("priority"),
            por_categoria=groups("category"),
            por_distrito=groups("district"),
            por_finca=groups("farm"),
            serie_semanal=[WeekOut(semana=w.start, planeadas=w.planeadas, cumplidas=w.cumplidas) for w in s.weekly],
        )


def _options(o: dict[str, list[str]]) -> OptionsOut:
    return OptionsOut(distritos=o["district"], fincas=o["farm"], categorias=o["category"])


class PlanDashboardOut(BaseModel):
    plan_id: int
    hoy_planta: date
    conteo_regresivo: CountdownOut | None  # hasta la fecha de finalización (o la fecha límite abierta más lejana)
    fecha_fin: date | None
    resumen: SummaryOut
    opciones: OptionsOut


@router.get("/api/v1/plans/{plan_id}/tablero")
def plan_dashboard(
    plan_id: int,
    filters: dash.Filters = Depends(filters_dep),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> PlanDashboardOut:
    d = service.for_plan(db, user, plan_id, today=today, filters=filters)
    return PlanDashboardOut(
        plan_id=d.plan.id,
        hoy_planta=today,
        conteo_regresivo=CountdownOut.of(d.countdown),
        fecha_fin=d.plan.end_date,
        resumen=SummaryOut.of(d.summary),
        opciones=_options(d.options),
    )


class DepartmentRowOut(BaseModel):
    departamento: DepartmentRefOut
    planes_activos: int
    indicadores: IndicatorsOut
    conteo_regresivo: CountdownOut | None


class ListedActionOut(BaseModel):
    id: int
    plan_id: int
    plan: str
    seq: int
    accion: str
    responsable: PersonOut | None
    fecha_limite: date
    condicion: str


class ScopeDashboardOut(BaseModel):
    hoy_planta: date
    departamento: DepartmentRefOut | None  # null = tablero de planta
    conteo_regresivo: CountdownOut | None  # fecha de finalización más próxima de los planes activos
    resumen: SummaryOut
    departamentos: list[DepartmentRowOut]
    opciones: OptionsOut
    acciones: list[ListedActionOut]  # del grupo filtrado, como máximo 50 (por fecha límite)
    acciones_total: int


@router.get("/api/v1/tablero")
def scope_dashboard(
    departamento_id: int | None = None,
    filters: dash.Filters = Depends(filters_dep),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ScopeDashboardOut:
    """Sin `departamento_id`: planta (solo quien ve todos los departamentos). Con él: ese departamento."""
    d = service.for_scope(db, user, department_id=departamento_id, today=today, filters=filters)
    return ScopeDashboardOut(
        hoy_planta=today,
        departamento=DepartmentRefOut.of(d.department) if d.department else None,
        conteo_regresivo=CountdownOut.of(d.countdown),
        resumen=SummaryOut.of(d.summary),
        departamentos=[
            DepartmentRowOut(
                departamento=DepartmentRefOut.of(r.department),
                planes_activos=r.active_plans,
                indicadores=IndicatorsOut.of(r.compliance),
                conteo_regresivo=CountdownOut.of(r.countdown),
            )
            for r in d.rows
        ],
        opciones=_options(d.options),
        acciones=[
            ListedActionOut(
                id=x.action.id,
                plan_id=x.action.plan_id,
                plan=x.action.plan.title,
                seq=x.action.seq,
                accion=x.action.action_text,
                responsable=PersonOut(id=x.action.responsible.id, nombre=x.action.responsible.full_name)
                if x.action.responsible
                else None,
                fecha_limite=x.action.due_date,
                condicion=x.condition,
            )
            for x in d.actions
        ],
        acciones_total=d.actions_total,
    )

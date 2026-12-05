"""Tableros (fase 8, reglas-negocio §4). Router delgado: visibilidad y agregados en app/services/dashboards.py."""

from dataclasses import replace
from datetime import date, datetime
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Query
from pydantic import AfterValidator, BaseModel, StringConstraints
from sqlalchemy.orm import Session

from app.config import plant_end_of_day_utc
from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.domain import dashboard as dash
from app.models import User
from app.routers.actions import DepartmentRefOut, PersonOut
from app.routers.indicators import IndicatorsOut
from app.services import dashboards as service
from app.services import progress_history as history
from app.validation_errors import ReglaInvalida

router = APIRouter(tags=["tableros"])

PriorityQ = Literal["alta", "media", "baja"]
ConditionQ = Literal["al_dia", "por_vencer", "vencida", "en_revision", "cumplida", "cumplida_tarde", "cancelada"]
# "en_proceso" = en progreso o en revisión (tarjeta "En proceso" del inicio; dash.STATUS_GROUPS)
StatusQ = Literal["pendiente", "en_progreso", "en_revision", "completada", "cancelada", "en_proceso"]
KindQ = Literal["areas", "infraestructura"]
MAX_SCOPES = 200
BAD_SCOPE = "Cada área debe ser el id del departamento o 'id:área'"


def _scope(token: str) -> tuple[int, str | None]:
    """ "5" = todo el departamento 5; "5:Ingeniería" = esa área del departamento 5. El error nunca repite el valor."""
    dept, sep, area = token.partition(":")
    if not dept.isdigit() or int(dept) <= 0:
        raise ReglaInvalida(BAD_SCOPE)
    if not sep:
        return int(dept), None
    area = " ".join(area.split())  # misma limpieza que el campo de la acción
    if not area or len(area) > 100:
        raise ReglaInvalida(BAD_SCOPE)
    return int(dept), area


ScopeToken = Annotated[str, StringConstraints(max_length=120), AfterValidator(_scope)]


def filters_dep(
    distrito: str | None = Query(None, max_length=100),  # un Query por parámetro: compartirlo cruza los alias
    finca: str | None = Query(None, max_length=100),
    categoria: str | None = Query(None, max_length=100),
    area: str | None = Query(None, max_length=100),
    prioridad: PriorityQ | None = None,
    estado: StatusQ | None = None,
    condicion: ConditionQ | None = None,
) -> dash.Filters:
    """Filtros del tablero: se aplican sobre lo que el actor ya ve (nunca amplían la visibilidad)."""
    return dash.Filters(
        district=distrito,
        farm=finca,
        category=categoria,
        area=area,
        priority=prioridad,
        status=estado,
        condition=condicion,
    )


class CountdownPlanOut(BaseModel):
    id: int
    titulo: str


class CountdownOut(BaseModel):
    fecha: date
    fin: datetime  # 23:59:59 de `fecha` en la planta, en UTC: el navegador solo resta instantes (§4.1)
    plan: CountdownPlanOut | None  # plan cuya fecha meta se muestra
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
            fin=plant_end_of_day_utc(c.target),
            plan=CountdownPlanOut(id=c.plan_id, titulo=c.plan_title or "") if c.plan_id is not None else None,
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
    areas: list[str]


class SummaryOut(BaseModel):
    por_estado: dict[str, int]
    por_condicion: dict[str, int]
    indicadores: IndicatorsOut
    por_prioridad: list[GroupOut]
    por_categoria: list[GroupOut]
    por_distrito: list[GroupOut]
    por_finca: list[GroupOut]
    por_area: list[GroupOut]  # sin grupo "sin dato"; vacío si nadie usa el área
    serie_semanal: list[WeekOut]
    # Estados agrupados (filtro `estado`): "en_proceso" = en progreso o en revisión. La web los usa tal cual (conteo
    # del inicio y lista filtrada del plan): la regla vive solo en dash.STATUS_GROUPS.
    grupos_estado: dict[str, list[str]]
    en_proceso: int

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
            por_area=groups("area"),
            serie_semanal=[WeekOut(semana=w.start, planeadas=w.planeadas, cumplidas=w.cumplidas) for w in s.weekly],
            grupos_estado={k: list(v) for k, v in dash.STATUS_GROUPS.items()},
            en_proceso=sum(s.by_status.get(st, 0) for st in dash.STATUS_GROUPS["en_proceso"]),
        )


def _options(o: dict[str, list[str]]) -> OptionsOut:
    return OptionsOut(distritos=o["district"], fincas=o["farm"], categorias=o["category"], areas=o["area"])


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


class ScopeOptionOut(BaseModel):
    departamento: DepartmentRefOut
    areas: list[str]


class ScopeDashboardOut(BaseModel):
    hoy_planta: date
    alcance: Literal["planta", "departamentos", "departamento"]  # sin departamento_id: planta o los del actor
    departamento: DepartmentRefOut | None  # null = planta o los departamentos del actor
    conteo_regresivo: CountdownOut | None  # fecha de finalización más próxima de los planes activos
    resumen: SummaryOut
    departamentos: list[DepartmentRowOut]
    opciones: OptionsOut
    alcances: list[ScopeOptionOut]  # filtro "Área": cada departamento visible y sus áreas (no cambia con filtros)
    acciones: list[ListedActionOut]  # del grupo filtrado, como máximo 50 (por fecha límite)
    acciones_total: int


@router.get("/api/v1/tablero")
def scope_dashboard(
    departamento_id: int | None = None,
    tipo: KindQ | None = None,  # tablero de áreas o de infraestructura (§4.1); sin él, todo lo visible
    areas: Annotated[list[ScopeToken], Query(max_length=MAX_SCOPES)] = [],  # noqa: B006 (FastAPI lo copia)
    filters: dash.Filters = Depends(filters_dep),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ScopeDashboardOut:
    """Sin `departamento_id`: todo lo que el actor ve (la planta para quien ve todos los departamentos; si no, sus
    departamentos). Con él: ese departamento. `areas` (repetible): "id" o "id:área"; unión, solo reduce."""
    if areas:
        filters = replace(filters, scopes=frozenset(cast(list[tuple[int, str | None]], areas)))
    d = service.for_scope(db, user, department_id=departamento_id, today=today, filters=filters, kind=tipo)
    return ScopeDashboardOut(
        hoy_planta=today,
        alcance=d.scope,  # type: ignore[arg-type]
        alcances=[
            ScopeOptionOut(departamento=DepartmentRefOut.of(o.department), areas=o.areas) for o in d.scope_options
        ],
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


# ---------- evolución del cumplimiento (§4.2) ----------


class EvolutionPointOut(BaseModel):
    fecha: date
    dia_plan: int | None  # día N del plan (el inicio es el día 1); null antes del inicio
    total: int  # sin canceladas, ese día
    cumplimiento: float | None  # completadas / total (0..1)
    avance_reportado: float | None  # promedio del % de avance (completadas = 100 %)
    esperado: float | None  # promedio del avance esperado por fechas de ese día


class EvolutionOut(BaseModel):
    hoy_planta: date
    inicio_plan: date | None
    desde: date  # primer punto
    completa: bool  # false: la historia de alguna acción empieza después de su creación (o aún no hay fotos)
    filtros_ignorados: list[str]  # estado y condición no se aplican a la evolución
    puntos: list[EvolutionPointOut]  # el último es hoy, calculado en vivo


def _evolution_out(e, today: date, filters: dash.Filters) -> EvolutionOut:
    return EvolutionOut(
        hoy_planta=today,
        inicio_plan=e.plan_start,
        desde=e.points[0].day,
        completa=e.complete,
        filtros_ignorados=[n for n, v in (("estado", filters.status), ("condicion", filters.condition)) if v],
        puntos=[
            EvolutionPointOut(
                fecha=p.day,
                dia_plan=p.plan_day,
                total=p.total,
                cumplimiento=p.cumplimiento,
                avance_reportado=p.avance_reportado,
                esperado=p.esperado,
            )
            for p in e.points
        ],
    )


@router.get("/api/v1/plans/{plan_id}/tablero/evolucion")
def plan_evolution(
    plan_id: int,
    filters: dash.Filters = Depends(filters_dep),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> EvolutionOut:
    """Evolución diaria del plan con los filtros de datos del tablero (estado y condición no se aplican)."""
    e = history.for_plan(db, user, plan_id, today=today, filters=filters)
    return _evolution_out(e, today, filters)


@router.get("/api/v1/tablero/evolucion")
def scope_evolution(
    departamento_id: int | None = None,
    tipo: KindQ | None = None,
    areas: Annotated[list[ScopeToken], Query(max_length=MAX_SCOPES)] = [],  # noqa: B006 (FastAPI lo copia)
    filters: dash.Filters = Depends(filters_dep),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> EvolutionOut:
    """Evolución del tablero de departamento o planta: mismo alcance y filtros de datos que `GET /tablero`."""
    if areas:
        filters = replace(filters, scopes=frozenset(cast(list[tuple[int, str | None]], areas)))
    e = history.for_scope(db, user, department_id=departamento_id, today=today, filters=filters, kind=tipo)
    return _evolution_out(e, today, filters)

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.domain.condition import Compliance
from app.domain.plans import PlanStatus as PlanState
from app.domain.plans import requires_reason
from app.models import Plan, User
from app.routers.actions import ActionOut, DepartmentRefOut, PersonOut
from app.routers.evidences import file_download
from app.routers.indicators import IndicatorsOut
from app.services import actions as actions_service
from app.services import imports, indicators
from app.services import plans as service

router = APIRouter(prefix="/api/v1/plans", tags=["planes"])

PlanStatus = Literal["borrador", "activo", "cerrado"]

# Nombre del campo en la API -> columna del modelo
API_FIELDS = {
    "titulo": "title",
    "fecha_inicio": "start_date",
    "fecha_fin": "end_date",
    "auditoria_id": "audit_id",
    "estado": "status",
}


class PlanTransitionOut(BaseModel):
    destino: str
    motivo_obligatorio: bool


class PlanOut(BaseModel):
    """Con lo que el usuario actual puede hacer: la UI solo oculta lo que no aplica."""

    id: int
    departamento_id: int
    departamento: DepartmentRefOut
    titulo: str
    fecha_inicio: date
    fecha_fin: date | None  # fecha de finalización (meta del conteo regresivo); null en planes anteriores a la fase 8
    auditoria_id: int | None
    estado: str
    transiciones_disponibles: list[PlanTransitionOut]
    editable: bool  # título, fechas (no cerrado)
    acciones_creables: bool
    responsable_obligatorio: bool  # al crear una acción (el jefe no podrá asignarlo después)
    reprogramable: bool  # «Reprogramar» en bloque; qué acciones entran lo dice el `editable` de cada una
    indicadores: IndicatorsOut  # calculados con hoy_planta y los días de aviso del departamento (§3, §4)
    hoy_planta: date

    @classmethod
    def of(cls, p: Plan, viewer: User, compliance: Compliance, today: date) -> "PlanOut":
        targets = service.available_targets(viewer, p)
        manage = service.can_manage(viewer) and p.status != PlanState.CERRADO
        return cls(
            id=p.id,
            departamento_id=p.department_id,
            departamento=DepartmentRefOut.of(p.department),
            titulo=p.title,
            fecha_inicio=p.start_date,
            fecha_fin=p.end_date,
            auditoria_id=p.audit_id,
            estado=p.status,
            transiciones_disponibles=[
                PlanTransitionOut(destino=t.value, motivo_obligatorio=requires_reason(PlanState(p.status), t))
                for t in targets
            ],
            editable=manage,
            acciones_creables=service.can_create_actions(viewer, p),
            responsable_obligatorio=service.responsible_required(viewer, p),
            reprogramable=service.can_reschedule(viewer, p),
            indicadores=IndicatorsOut.of(compliance),
            hoy_planta=today,
        )

    @classmethod
    def one(cls, p: Plan, viewer: User, today: date) -> "PlanOut":
        return cls.of(p, viewer, indicators.for_plan(p, today), today)


class PlanDetailOut(PlanOut):
    acciones: list[ActionOut]
    archivo_original_descargable: bool  # plan importado con archivo guardado y el actor es aprobador

    @classmethod
    def of(cls, p: Plan, viewer: User, db: Session, today: date) -> "PlanDetailOut":
        return cls(
            **PlanOut.one(p, viewer, today).model_dump(),
            acciones=ActionOut.many(db, viewer, list(p.actions), today),
            archivo_original_descargable=imports.can_download_original(db, viewer, p),
        )


class PlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    departamento_id: int
    titulo: str = Field(min_length=1, max_length=255)
    fecha_inicio: date
    fecha_fin: date  # obligatoria en todo plan nuevo (fase 8)
    auditoria_id: int | None = None
    estado: Literal["borrador", "activo"] = "activo"


class PlanPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")  # el departamento no cambia tras crear el plan

    titulo: str | None = Field(None, min_length=1, max_length=255)
    fecha_inicio: date | None = None
    fecha_fin: date | None = None  # se cambia, no se vacía (null se ignora)
    auditoria_id: int | None = None
    estado: PlanStatus | None = None
    motivo: str | None = Field(None, max_length=1000)  # obligatorio para reabrir un plan cerrado


@router.get("")
def list_plans(
    departamento_id: int | None = Query(None),
    estado: PlanStatus | None = Query(None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> list[PlanOut]:
    plans = service.list_visible(
        db, user, department_id=departamento_id, status=PlanState(estado) if estado is not None else None
    )
    compliance = indicators.for_plans(db, plans, today)
    return [PlanOut.of(p, user, compliance[p.id], today) for p in plans]


@router.get("/{plan_id}")
def get_plan(
    plan_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> PlanDetailOut:
    return PlanDetailOut.of(service.get(db, user, plan_id), user, db, today)


@router.get("/{plan_id}/archivo-original")
def download_original(plan_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> FileResponse:
    """Archivo original de un plan importado: solo aprobadores (coordinador de planta o admin); cada descarga queda
    en audit_log."""
    d = imports.open_original(db, user, plan_id)
    return file_download(d.path, d.mime_type, d.file_name)


@router.get("/{plan_id}/responsables-posibles")
def possible_responsibles(
    plan_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> list[PersonOut]:
    return [PersonOut(id=u.id, nombre=u.full_name) for u in service.possible_responsibles(db, user, plan_id)]


class SuggestionsOut(BaseModel):
    distritos: list[str]
    fincas: list[str]
    categorias: list[str]
    areas: list[str]


@router.get("/{plan_id}/sugerencias")
def suggestions(plan_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> SuggestionsOut:
    """Valores ya usados en el departamento del plan, para el formulario de acciones."""
    s = service.suggestions(db, user, plan_id)
    return SuggestionsOut(distritos=s["district"], fincas=s["farm"], categorias=s["category"], areas=s["area"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_plan(
    body: PlanIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> PlanOut:
    plan = service.create(
        db,
        user,
        department_id=body.departamento_id,
        title=body.titulo,
        start_date=body.fecha_inicio,
        end_date=body.fecha_fin,
        audit_id=body.auditoria_id,
        status=body.estado,
    )
    return PlanOut.one(plan, user, today)


@router.patch("/{plan_id}")
def update_plan(
    plan_id: int,
    body: PlanPatch,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> PlanOut:
    sent = body.model_dump(exclude_unset=True)
    # null solo vale para `auditoria_id`; en los demás campos se ignora
    changes = {API_FIELDS[k]: v for k, v in sent.items() if k in API_FIELDS and (v is not None or k == "auditoria_id")}
    return PlanOut.one(service.update(db, user, plan_id, changes, reason=body.motivo), user, today)


class ReprogramarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acciones: list[int] = Field(min_length=1, max_length=500)
    fecha_limite: date
    motivo: str = Field(max_length=1000)  # obligatorio: vacío o solo espacios -> 422 del servicio


class ReprogramarOut(BaseModel):
    reprogramadas: int
    sin_cambio: int  # ya tenían esa fecha


@router.post("/{plan_id}/reprogramar")
def reschedule_actions(
    plan_id: int, body: ReprogramarIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> ReprogramarOut:
    """Reprogramar en bloque (decisión del cliente, 2026-12-05): todo o nada, con motivo, un aviso por responsable."""
    r = actions_service.reschedule(db, user, plan_id, body.acciones, body.fecha_limite, reason=body.motivo)
    return ReprogramarOut(reprogramadas=r.changed, sin_cambio=r.unchanged)

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import Plan, User
from app.routers.actions import ActionOut
from app.services import plans as service

router = APIRouter(prefix="/api/v1/plans", tags=["planes"])

PlanStatus = Literal["borrador", "activo", "cerrado"]

# Nombre del campo en la API -> columna del modelo
API_FIELDS = {"titulo": "title", "fecha_inicio": "start_date", "auditoria_id": "audit_id", "estado": "status"}


class PlanOut(BaseModel):
    id: int
    departamento_id: int
    titulo: str
    fecha_inicio: date
    auditoria_id: int | None
    estado: str

    @classmethod
    def of(cls, p: Plan) -> "PlanOut":
        return cls(
            id=p.id,
            departamento_id=p.department_id,
            titulo=p.title,
            fecha_inicio=p.start_date,
            auditoria_id=p.audit_id,
            estado=p.status,
        )


class PlanDetailOut(PlanOut):
    acciones: list[ActionOut]

    @classmethod
    def of(cls, p: Plan) -> "PlanDetailOut":
        return cls(**PlanOut.of(p).model_dump(), acciones=[ActionOut.of(a) for a in p.actions])


class PlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    departamento_id: int
    titulo: str = Field(min_length=1, max_length=255)
    fecha_inicio: date
    auditoria_id: int | None = None
    estado: Literal["borrador", "activo"] = "activo"


class PlanPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")  # el departamento no cambia tras crear el plan

    titulo: str | None = Field(None, min_length=1, max_length=255)
    fecha_inicio: date | None = None
    auditoria_id: int | None = None
    estado: PlanStatus | None = None
    motivo: str | None = Field(None, max_length=1000)  # obligatorio para reabrir un plan cerrado


@router.get("")
def list_plans(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[PlanOut]:
    return [PlanOut.of(p) for p in service.list_visible(db, user)]


@router.get("/{plan_id}")
def get_plan(plan_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> PlanDetailOut:
    return PlanDetailOut.of(service.get(db, user, plan_id))


@router.post("", status_code=status.HTTP_201_CREATED)
def create_plan(body: PlanIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> PlanOut:
    plan = service.create(
        db,
        user,
        department_id=body.departamento_id,
        title=body.titulo,
        start_date=body.fecha_inicio,
        audit_id=body.auditoria_id,
        status=body.estado,
    )
    return PlanOut.of(plan)


@router.patch("/{plan_id}")
def update_plan(
    plan_id: int, body: PlanPatch, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> PlanOut:
    sent = body.model_dump(exclude_unset=True)
    # null solo vale para `auditoria_id`; en los demás campos se ignora
    changes = {API_FIELDS[k]: v for k, v in sent.items() if k in API_FIELDS and (v is not None or k == "auditoria_id")}
    return PlanOut.of(service.update(db, user, plan_id, changes, reason=body.motivo))

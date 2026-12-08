from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.domain.condition import DEFAULT_WARN_DAYS
from app.models import Department, User
from app.services import departments as service

router = APIRouter(prefix="/api/v1/departments", tags=["departamentos"])

# Nombre del campo en la API -> columna del modelo
API_FIELDS = {
    "codigo": "code",
    "nombre": "name",
    "sede": "site",
    "dias_aviso": "warn_days",
    "activo": "active",
    "tipo": "kind",
}
# Tablero donde salen sus planes (reglas-negocio §4.1); lo cambia el admin
Kind = Literal["areas", "infraestructura"]  # lo que elige el admin
# «contratistas» (compromisos, §11.10) lo pone solo el sistema: sale, pero no se elige
KindOut = Literal["areas", "infraestructura", "contratistas"]


class DepartmentOut(BaseModel):
    id: int
    codigo: str
    nombre: str
    sede: str | None
    dias_aviso: int
    activo: bool
    tipo: KindOut

    @classmethod
    def of(cls, d: Department) -> "DepartmentOut":
        return cls(
            id=d.id, codigo=d.code, nombre=d.name, sede=d.site, dias_aviso=d.warn_days, activo=d.active, tipo=d.kind
        )


class DepartmentIn(BaseModel):
    codigo: str = Field(min_length=1, max_length=20)
    nombre: str = Field(min_length=1, max_length=120)
    sede: str | None = Field(None, max_length=120)
    dias_aviso: int = Field(DEFAULT_WARN_DAYS, ge=0, le=365)  # umbral "por vencer" (reglas-negocio §3)
    tipo: Kind = "areas"


class DepartmentPatch(BaseModel):
    codigo: str | None = Field(None, min_length=1, max_length=20)
    nombre: str | None = Field(None, min_length=1, max_length=120)
    sede: str | None = Field(None, max_length=120)
    dias_aviso: int | None = Field(None, ge=0, le=365)
    activo: bool | None = None
    tipo: Kind | None = None


@router.get("")
def list_departments(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[DepartmentOut]:
    return [DepartmentOut.of(d) for d in service.list_visible(db, user)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_department(
    body: DepartmentIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> DepartmentOut:
    dept = service.create(
        db, user, code=body.codigo, name=body.nombre, site=body.sede, warn_days=body.dias_aviso, kind=body.tipo
    )
    return DepartmentOut.of(dept)


@router.patch("/{dept_id}")
def update_department(
    dept_id: int, body: DepartmentPatch, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> DepartmentOut:
    sent = body.model_dump(exclude_unset=True)
    # null solo vale para `sede`; en los demás campos se ignora
    changes = {API_FIELDS[k]: v for k, v in sent.items() if v is not None or k == "sede"}
    return DepartmentOut.of(service.update(db, user, dept_id, changes))

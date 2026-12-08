"""Contratistas (reglas-negocio §11). Router delgado: permisos y reglas en app/services/contractors.py,
contractor_reviewers.py y contractor_imports.py.

Las rutas fijas (`/revisores`, `/importar/…`, `/contratos/…`) van antes que `/{contratista_id}`.
"""

from datetime import date, datetime

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.domain import permissions as p
from app.domain.contractors import Category, RiskLevel, Scope, Topic
from app.importers.excel_contractors import TEMPLATE_PATH, ContractorDraft
from app.models import Contractor, ContractorContract, User
from app.routers.evidences import file_download
from app.routers.imports import XLSX, read_upload
from app.services import contractor_imports as imports_service
from app.services import contractor_reviewers as reviewers_service
from app.services import contractors as service
from app.services.actors import actor_of

router = APIRouter(prefix="/api/v1/contratistas", tags=["contratistas"])

TEMPLATE_NAME = "plantilla_contratistas.xlsx"
CONTRACT_UPLOAD_PATH = "/api/v1/contratistas/{contratista_id}/contratos"

# Nombre en la API -> campo del modelo (ficha).
API_FIELDS = {
    "nombre": "name",
    "contacto": "contact_name",
    "telefono": "phone",
    "correo": "email",
    "finca": "farm",
    "area_usuaria": "user_area",
    "servicio": "service",
    "razon_social": "legal_name",
    "nit": "tax_id",
    "representante_legal": "legal_representative",
    "trabajadores_asignados": "workers_assigned",
    "trabajadores_totales": "workers_total",
    "usa_subcontratistas": "uses_subcontractors",
    "subcontratistas": "subcontractors",
    "alcance": "activity_scope",
    "riesgo": "risk_level",
}


# ---------- salida ----------


class PersonRefOut(BaseModel):
    id: int
    nombre: str


class ContractOut(BaseModel):
    id: int
    numero: str
    inicio: date
    fin: date
    vencido: bool  # fin < hoy en la planta (los avisos de vencimiento son de la etapa 2)
    archivo: str
    tamano: int
    subido_por: PersonRefOut
    subido_en: datetime

    @classmethod
    def of(cls, k: ContractorContract, today: date) -> "ContractOut":
        return cls(
            id=k.id,
            numero=k.number,
            inicio=k.start_date,
            fin=k.end_date,
            vencido=k.end_date < today,
            archivo=k.file_name,
            tamano=k.size_bytes,
            subido_por=PersonRefOut(id=k.uploader.id, nombre=k.uploader.full_name),
            subido_en=k.uploaded_at,
        )


class ContractorListOut(BaseModel):
    id: int
    nombre: str
    categorias: list[Category]
    contacto: str | None
    telefono: str | None
    correo: str | None
    finca: str | None
    area_usuaria: str | None
    servicio: str | None
    activo: bool

    @classmethod
    def fields_of(cls, c: Contractor) -> dict:
        return {
            "id": c.id,
            "categorias": service.categories_of(c),
            "activo": c.active,
            **{api: getattr(c, model) for api, model in API_FIELDS.items() if api in cls.model_fields},
        }

    @classmethod
    def of(cls, c: Contractor) -> "ContractorListOut":
        return cls(**cls.fields_of(c))


class TemplateRefOut(BaseModel):
    codigo: str
    version: str


class ContractorOut(ContractorListOut):
    razon_social: str | None
    nit: str | None
    representante_legal: str | None
    trabajadores_asignados: int | None
    trabajadores_totales: int | None
    usa_subcontratistas: bool | None
    subcontratistas: str | None
    alcance: Scope | None
    riesgo: RiskLevel | None
    cuestionario: TemplateRefOut
    editable: bool  # puede cambiar la ficha, activarla o desactivarla y subir contratos
    contratos_visibles: bool
    contrato_subible: bool  # puede subir un contrato ahora (edita contratistas y este está activo)
    contratos: list[ContractOut]  # vacía si no los puede ver; el primero es el vigente (inicio más reciente)

    @classmethod
    def of_detail(cls, c: Contractor, viewer: User, today: date) -> "ContractorOut":
        a = actor_of(viewer)
        visible = p.can_view_contracts(a)
        return cls(
            **cls.fields_of(c),
            cuestionario=TemplateRefOut(codigo=c.template_code, version=c.template_version),
            editable=p.can_edit_contractors(a),
            contratos_visibles=visible,
            contrato_subible=p.can_edit_contractors(a) and c.active,
            contratos=[ContractOut.of(k, today) for k in c.contracts] if visible else [],
        )


# ---------- entrada ----------


class ContractorPatch(BaseModel):
    """Solo cambian los campos enviados; `null` vacía el dato (salvo la empresa)."""

    model_config = ConfigDict(extra="forbid")

    nombre: str | None = Field(None, max_length=500)
    contacto: str | None = Field(None, max_length=500)
    telefono: str | None = Field(None, max_length=500)
    correo: str | None = Field(None, max_length=500)
    finca: str | None = Field(None, max_length=500)
    area_usuaria: str | None = Field(None, max_length=500)
    servicio: str | None = Field(None, max_length=500)
    razon_social: str | None = Field(None, max_length=500)
    nit: str | None = Field(None, max_length=500)
    representante_legal: str | None = Field(None, max_length=500)
    trabajadores_asignados: int | None = None
    trabajadores_totales: int | None = None
    usa_subcontratistas: bool | None = None
    subcontratistas: str | None = Field(None, max_length=2000)
    alcance: Scope | None = None
    riesgo: RiskLevel | None = None
    categorias: list[Category] | None = Field(None, max_length=len(Category))

    def fields(self) -> dict:
        sent = self.model_fields_set
        return {model: getattr(self, api) for api, model in API_FIELDS.items() if api in sent}


class ContractorIn(ContractorPatch):
    nombre: str = Field(min_length=1, max_length=500)
    categorias: list[Category] = Field(min_length=1, max_length=len(Category))


# ---------- lista, alta y ficha ----------


@router.get("")
def list_contractors(
    incluir_inactivos: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> list[ContractorListOut]:
    return [ContractorListOut.of(c) for c in service.list_contractors(db, user, include_inactive=incluir_inactivos)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create(
    body: ContractorIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    c = service.create(db, user, body.fields(), list(body.categorias))
    return ContractorOut.of_detail(c, user, today)


# ---------- revisores por tema ----------


class TopicReviewersOut(BaseModel):
    tema: Topic
    revisores: list[PersonRefOut]


class ReviewersOut(BaseModel):
    temas: list[TopicReviewersOut]
    candidatos: list[PersonRefOut]  # elegibles: marca de revisor o Aprobador

    @classmethod
    def of(cls, assigned: dict[Topic, list[User]], candidates: list[User]) -> "ReviewersOut":
        return cls(
            temas=[
                TopicReviewersOut(tema=t, revisores=[PersonRefOut(id=u.id, nombre=u.full_name) for u in assigned[t]])
                for t in Topic
            ],
            candidatos=[PersonRefOut(id=u.id, nombre=u.full_name) for u in candidates],
        )


class TopicReviewersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usuarios: list[int] = Field(max_length=100)


@router.get("/revisores")
def reviewers(user: User = Depends(current_user), db: Session = Depends(get_db)) -> ReviewersOut:
    return ReviewersOut.of(*reviewers_service.overview(db, user))


@router.put("/revisores/{tema}")
def set_reviewers(
    tema: Topic, body: TopicReviewersIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> ReviewersOut:
    reviewers_service.set_topic(db, user, tema, body.usuarios)
    return ReviewersOut.of(*reviewers_service.overview(db, user))


# ---------- importador ----------


class ImportRowOut(BaseModel):
    fila: int
    nombre: str
    categorias: list[Category]
    contacto: str | None
    telefono: str | None
    correo: str | None
    finca: str | None
    area_usuaria: str | None
    servicio: str | None

    @classmethod
    def of(cls, d: ContractorDraft) -> "ImportRowOut":
        f = d.fields
        return cls(
            fila=d.row,
            nombre=d.name,
            categorias=list(d.categories),
            contacto=f.get("contact_name"),
            telefono=f.get("phone"),
            correo=f.get("email"),
            finca=f.get("farm"),
            area_usuaria=f.get("user_area"),
            servicio=f.get("service"),
        )


class SkippedOut(BaseModel):
    fila: int
    motivo: str


class ImportPreviewOut(BaseModel):
    lote_id: int
    archivo: str
    hoja: str
    contratistas: list[ImportRowOut]
    advertencias: list[str]
    omitidas: list[SkippedOut]


class ImportConfirmOut(BaseModel):
    creados: int


@router.get("/importar/plantilla")
def import_template(user: User = Depends(current_user)) -> FileResponse:
    imports_service.ensure_can_import(user)
    return FileResponse(TEMPLATE_PATH, media_type=XLSX, filename=TEMPLATE_NAME)


@router.post("/importar/vista-previa")
async def import_preview(
    archivo: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)
) -> ImportPreviewOut:
    imports_service.ensure_can_import(user)
    data = await read_upload(archivo)
    r = imports_service.preview(db, user, data=data, file_name=archivo.filename or "")
    return ImportPreviewOut(
        lote_id=r.batch.id,
        archivo=r.batch.file_name,
        hoja=r.preview.sheet,
        contratistas=[ImportRowOut.of(d) for d in r.preview.drafts],
        advertencias=r.preview.warnings,
        omitidas=[SkippedOut(fila=s.row, motivo=s.reason) for s in r.preview.skipped],
    )


@router.post("/importar/{lote_id}/confirmar", status_code=status.HTTP_201_CREATED)
async def import_confirm(
    lote_id: int,
    archivo: UploadFile = File(...),
    acepta_omitidas: bool = Form(False),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ImportConfirmOut:
    imports_service.ensure_can_import(user)
    data = await read_upload(archivo)
    created = imports_service.confirm(db, user, lote_id, data=data, accept_skipped=acepta_omitidas)
    return ImportConfirmOut(creados=len(created))


@router.post("/importar/{lote_id}/descartar", status_code=status.HTTP_204_NO_CONTENT)
def import_discard(lote_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    imports_service.discard(db, user, lote_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- contratos ----------


@router.get("/contratos/{contrato_id}/archivo")
def contract_file(contrato_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> FileResponse:
    d = service.open_contract(db, user, contrato_id)
    return file_download(d.path, d.mime_type, d.file_name)


@router.post("/{contratista_id}/contratos", status_code=status.HTTP_201_CREATED)
def add_contract(
    contratista_id: int,
    archivo: UploadFile = File(...),
    numero: str = Form(..., max_length=500),
    inicio: date = Form(...),
    fin: date = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    service.ensure_can_edit(user)
    service.add_contract(
        db, user, contratista_id, archivo.file, archivo.filename, service.ContractIn(numero, inicio, fin)
    )
    return ContractorOut.of_detail(service.get(db, user, contratista_id), user, today)


# ---------- un contratista ----------


@router.get("/{contratista_id}")
def detail(
    contratista_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    return ContractorOut.of_detail(service.get(db, user, contratista_id), user, today)


@router.patch("/{contratista_id}")
def update(
    contratista_id: int,
    body: ContractorPatch,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    c = service.get(db, user, contratista_id)
    cats = list(body.categorias) if "categorias" in body.model_fields_set and body.categorias is not None else None
    if "categorias" in body.model_fields_set and body.categorias is None:
        cats = []  # «sin categorías» no se permite: el servicio responde 422
    c = service.update(db, user, c, body.fields(), cats)
    return ContractorOut.of_detail(c, user, today)


@router.post("/{contratista_id}/desactivar")
def deactivate(
    contratista_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    c = service.set_active(db, user, service.get(db, user, contratista_id), False)
    return ContractorOut.of_detail(c, user, today)


@router.post("/{contratista_id}/reactivar")
def reactivate(
    contratista_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    c = service.set_active(db, user, service.get(db, user, contratista_id), True)
    return ContractorOut.of_detail(c, user, today)

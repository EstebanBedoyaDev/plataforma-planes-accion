"""Importador de Excel (reglas-negocio §9). Router delgado: permisos y reglas en app/services/imports.py."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.importers.excel_plan import DEFAULT_PRIORITY_DAYS, MAX_PRIORITY_DAYS, PRIORITIES, TEMPLATE_PATH, ActionDraft
from app.models import User
from app.routers.actions import DepartmentRefOut, PersonOut
from app.services import imports as service

router = APIRouter(prefix="/api/v1/imports", tags=["importador"])

MAX_UPLOAD = service.MAX_UPLOAD
MAX_REQUEST = MAX_UPLOAD + 512 * 1024  # el archivo más el resto del formulario multipart
TOO_LARGE = "Archivo demasiado grande (máx. 10 MB)"
EXTENSIONS = (".xlsx", ".xlsm")
TEMPLATE_NAME = "plantilla_plan_de_accion.xlsx"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def read_upload(archivo: UploadFile) -> bytes:
    if not (archivo.filename or "").lower().endswith(EXTENSIONS):
        raise HTTPException(415, "Solo se aceptan archivos .xlsx / .xlsm")
    data = await archivo.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, TOO_LARGE)
    return data


# ---------- vista previa ----------


class PreviewRowOut(BaseModel):
    fila: int
    n: int | None
    hallazgo: str | None
    accion: str | None
    evidencia: str | None
    responsable: str | None  # nombre tal como viene en el Excel
    responsable_id: int | None  # resuelto por alias del departamento
    prioridad: str
    distrito: str | None
    finca: str | None
    categoria: str | None
    area: str | None  # Infraestructura: su columna "Responsable" (áreas)
    fecha_inicio: date | None
    fecha_limite: date | None
    sin_fecha: bool  # Infraestructura: la fecha límite se fija al confirmar según la prioridad
    estado: str
    estado_excel: str | None
    condicion: str | None
    dias_restantes: int | None

    @classmethod
    def of(cls, a: ActionDraft) -> "PreviewRowOut":
        return cls(
            fila=a.row,
            n=a.seq,
            hallazgo=a.finding,
            accion=a.action_text,
            evidencia=a.expected_evidence,
            responsable=a.responsible_raw,
            responsable_id=a.responsible_user_id,
            prioridad=a.priority,
            distrito=a.district,
            finca=a.farm,
            categoria=a.category,
            area=a.area,
            fecha_inicio=a.start_date,
            fecha_limite=a.due_date,
            sin_fecha=a.needs_due,
            estado=a.status.value,
            estado_excel=a.status_raw,
            condicion=a.condition,
            dias_restantes=a.days_remaining,
        )


class SkippedRowOut(BaseModel):
    fila: int
    motivo: str


class DuplicateOut(BaseModel):
    plan_id: int
    titulo: str


class SummaryOut(BaseModel):
    total: int
    vencidas: int
    por_vencer: int
    por_condicion: dict[str, int]
    cumplimiento_a_la_fecha: float | None
    avance_plan: float | None


class PreviewOut(BaseModel):
    lote_id: int
    archivo: str
    perfil: str
    plantilla: bool
    departamento: DepartmentRefOut
    dias_aviso: int
    departamento_sugerido: str | None  # deducido del archivo: solo una sugerencia
    titulo_sugerido: str
    fecha_inicio: date | None
    fecha_limite_mas_lejana: date | None  # sugerencia para la fecha de finalización (obligatoria al confirmar)
    hoy_planta: date
    filas_sin_fecha: int
    por_prioridad_sin_fecha: dict[str, int]
    dias_prioridad_por_defecto: dict[str, int]
    resumen: SummaryOut
    filas: list[PreviewRowOut]
    advertencias: list[str]
    sin_resolver: list[str]
    filas_omitidas: list[SkippedRowOut]
    duplicado: DuplicateOut | None
    candidatos: list[PersonOut]

    @classmethod
    def of(cls, r: service.PreviewResult) -> "PreviewOut":
        p, s = r.preview, r.preview.summary
        by_cond = s["por_condicion"]
        return cls(
            lote_id=r.batch.id,
            archivo=p.file_name,
            perfil=p.profile.value,
            plantilla=p.template,
            departamento=DepartmentRefOut.of(r.department),
            dias_aviso=r.department.warn_days,
            departamento_sugerido=p.department_name,
            titulo_sugerido=p.title or p.file_name.rsplit(".", 1)[0],
            fecha_inicio=p.plan_start,
            fecha_limite_mas_lejana=p.plan_end,
            hoy_planta=p.as_of,
            filas_sin_fecha=sum(a.needs_due for a in p.actions),
            por_prioridad_sin_fecha={k: sum(a.needs_due and a.priority == k for a in p.actions) for k in PRIORITIES},
            dias_prioridad_por_defecto=DEFAULT_PRIORITY_DAYS,
            resumen=SummaryOut(
                total=s["total"],
                vencidas=by_cond.get("vencida", 0),
                por_vencer=by_cond.get("por_vencer", 0),
                por_condicion=by_cond,
                cumplimiento_a_la_fecha=s["cumplimiento_a_la_fecha"],
                avance_plan=s["avance_plan"],
            ),
            filas=[PreviewRowOut.of(a) for a in p.actions],
            advertencias=p.warnings,
            sin_resolver=p.unresolved_responsibles,
            filas_omitidas=[SkippedRowOut(fila=x.row, motivo=x.reason) for x in p.skipped],
            duplicado=DuplicateOut(plan_id=r.duplicate.plan_id, titulo=r.duplicate.title) if r.duplicate else None,
            candidatos=[PersonOut(id=u.id, nombre=u.full_name) for u in r.candidates],
        )


@router.post("/preview")
async def preview(
    archivo: UploadFile = File(...),
    departamento_id: int = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> PreviewOut:
    """Analiza un Excel para el departamento elegido. Solo registra el lote en `preview`: no crea planes ni alias."""
    service.ensure_can_import(user)
    data = await read_upload(archivo)
    result = service.preview(
        db, user, data=data, file_name=archivo.filename or "", department_id=departamento_id, today=today
    )
    return PreviewOut.of(result)


# ---------- confirmación y descarte ----------


class ResponsibleDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nombre: str = Field(min_length=1, max_length=160)
    usuario_id: int | None  # None = sin responsable


class PriorityDaysIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alta: int = Field(ge=1, le=MAX_PRIORITY_DAYS)
    media: int = Field(ge=1, le=MAX_PRIORITY_DAYS)
    baja: int = Field(ge=1, le=MAX_PRIORITY_DAYS)


class DecisionsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str = Field(min_length=1, max_length=255)
    fecha_fin: date  # fecha de finalización del plan (obligatoria, fase 8)
    dias_prioridad: PriorityDaysIn | None = None  # obligatoria si hay filas sin fecha límite
    estado: Literal["borrador", "activo"] = "borrador"
    responsables: list[ResponsibleDecisionIn] = Field(default_factory=list, max_length=500)
    acepta_duplicado: bool = False
    acepta_omitidas: bool = False


class ConfirmOut(BaseModel):
    plan_id: int


def _decisions(raw: str) -> DecisionsIn:
    """`decisiones` llega como JSON en un campo del formulario (junto al archivo): mismos 422 por campo."""
    try:
        return DecisionsIn.model_validate_json(raw)
    except ValidationError as e:
        raise RequestValidationError([{**err, "loc": ("body", "decisiones", *err["loc"])} for err in e.errors()]) from e


@router.post("/{lote_id}/confirm", status_code=status.HTTP_201_CREATED)
async def confirm(
    lote_id: int,
    archivo: UploadFile = File(...),
    decisiones: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ConfirmOut:
    """Vuelve a analizar el archivo reenviado (debe ser el mismo de la vista previa) y crea el plan."""
    service.ensure_can_import(user)
    body = _decisions(decisiones)
    data = await read_upload(archivo)
    plan = service.confirm(
        db,
        user,
        lote_id,
        data=data,
        decisions=service.Decisions(
            title=body.titulo,
            status=body.estado,
            responsibles={r.nombre: r.usuario_id for r in body.responsables},
            accept_duplicate=body.acepta_duplicado,
            accept_skipped=body.acepta_omitidas,
            end_date=body.fecha_fin,
            days_by_priority=body.dias_prioridad.model_dump() if body.dias_prioridad else None,
        ),
        today=today,
    )
    return ConfirmOut(plan_id=plan.id)


@router.post("/{lote_id}/discard", status_code=status.HTTP_204_NO_CONTENT)
def discard(lote_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    service.discard(db, user, lote_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- plantilla oficial ----------


@router.get("/plantilla")
def template(user: User = Depends(current_user)) -> FileResponse:
    service.ensure_can_import(user)
    return FileResponse(TEMPLATE_PATH, media_type=XLSX, filename=TEMPLATE_NAME)

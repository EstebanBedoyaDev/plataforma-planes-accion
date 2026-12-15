"""Contratistas (reglas-negocio §11). Router delgado: permisos y reglas en app/services/contractors.py,
contractor_reviewers.py, contractor_imports.py y contractor_answers.py (cuestionario, bandeja y resumen).

Las rutas fijas (`/revisores`, `/importar/…`, `/contratos/…`, `/por-revisar`, `/resumen`, `/archivos/…`,
`/envios/…`) van antes que `/{contratista_id}`.
"""

from datetime import date, datetime

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.domain import contractor_questionnaire as q
from app.domain import permissions as p
from app.domain.contractors import Category, RiskLevel, Scope, Topic
from app.importers.excel_contractors import TEMPLATE_PATH, ContractorDraft
from app.models import Contractor, ContractorContract, ContractorFile, ContractorSubmission, User
from app.routers.evidences import DOWNLOAD_HEADERS, file_download
from app.routers.imports import XLSX, read_upload
from app.services import contractor_answers as answers_service
from app.services import contractor_commitments as commitments_service
from app.services import contractor_exports as exports_service
from app.services import contractor_imports as imports_service
from app.services import contractor_reviewers as reviewers_service
from app.services import contractors as service
from app.services.actors import actor_of

router = APIRouter(prefix="/api/v1/contratistas", tags=["contratistas"])

TEMPLATE_NAME = "plantilla_contratistas.xlsx"
CONTRACT_UPLOAD_PATH = "/api/v1/contratistas/{contratista_id}/contratos"
REQUIREMENT_UPLOAD_PATH = "/api/v1/contratistas/{contratista_id}/requisitos/{clave}/archivos"
PREVIEW_MIMES = frozenset(
    {"application/pdf", "image/jpeg", "image/png"}
)  # la bandeja los muestra; el resto se descarga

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
    # Estado calculado (§11.6): nunca se guarda
    estado: q.Status
    chequeados: int  # requisitos aplicables aceptados (sin los vencidos)
    aplicables: int
    # «Vence el» de los aceptados (etapa 2, 2026-12-08): chips «Vence pronto» y «Vencido» en la lista y la ficha
    documentos_por_vencer: int
    documentos_vencidos: int

    @classmethod
    def fields_of(cls, c: Contractor, ev: q.Evaluation) -> dict:
        return {
            "id": c.id,
            "categorias": service.categories_of(c),
            "activo": c.active,
            "estado": ev.status,
            "chequeados": ev.checked,
            "aplicables": ev.total,
            "documentos_por_vencer": len(ev.expiring),
            "documentos_vencidos": len(ev.expired),
            **{api: getattr(c, model) for api, model in API_FIELDS.items() if api in cls.model_fields},
        }

    @classmethod
    def of(cls, c: Contractor, ev: q.Evaluation) -> "ContractorListOut":
        return cls(**cls.fields_of(c, ev))


class FileOut(BaseModel):
    id: int
    nombre: str
    tipo: str  # MIME detectado por contenido
    tamano: int
    previsualizable: bool  # PDF o imagen: la bandeja lo muestra; Word y Excel se descargan
    subido_por: PersonRefOut
    subido_en: datetime
    retirable: bool = False  # «Quitar» (subido por error, envío por revisar): quien lo subió o un Aprobador

    @classmethod
    def of(cls, f: ContractorFile, uploader: User, *, retirable: bool = False) -> "FileOut":
        return cls(
            retirable=retirable,
            id=f.id,
            nombre=f.file_name,
            tipo=f.mime_type,
            tamano=f.size_bytes,
            previsualizable=f.mime_type in PREVIEW_MIMES,
            subido_por=PersonRefOut(id=uploader.id, nombre=uploader.full_name),
            subido_en=f.uploaded_at,
        )


def _person(u: User | None) -> PersonRefOut | None:
    return PersonRefOut(id=u.id, nombre=u.full_name) if u is not None else None


class SubmissionOut(BaseModel):
    id: int
    respuesta: q.Answer
    compromiso: date | None
    nota: str | None  # explicación del N/A u observación del «Sí»
    estado: q.Review
    enviado_por: PersonRefOut
    enviado_en: datetime
    revisado_por: PersonRefOut | None
    revisado_en: datetime | None
    motivo: str | None  # del rechazo
    vence: date | None  # «Vence el» de un «Sí»
    reabierto_por: PersonRefOut | None
    reabierto_en: datetime | None
    motivo_reapertura: str | None
    archivos: list[FileOut]

    @classmethod
    def of(
        cls, db: Session, s: ContractorSubmission, *, with_files: bool, retirable_files: frozenset[int] = frozenset()
    ) -> "SubmissionOut":
        files = (
            [FileOut.of(f, db.get(User, f.uploaded_by), retirable=f.id in retirable_files) for f in s.files]
            if with_files
            else []
        )
        return cls(
            id=s.id,
            respuesta=q.Answer(s.answer),
            compromiso=s.commitment_date,
            nota=s.note,
            estado=q.Review(s.status),
            enviado_por=_person(s.submitter),
            enviado_en=s.submitted_at,
            revisado_por=_person(s.reviewer),
            revisado_en=s.reviewed_at,
            motivo=s.review_comment,
            vence=s.expires_on,
            reabierto_por=_person(s.reopener),
            reabierto_en=s.reopened_at,
            motivo_reapertura=s.reopen_reason,
            archivos=files,
        )


class RequirementOut(BaseModel):
    clave: str
    nombre: str  # nombre corto
    texto: str
    tema: Topic
    aplica: q.Applies
    respuestas_permitidas: list[q.Answer]
    exige_archivo: bool
    envio: SubmissionOut | None  # el último (el estado del requisito)
    respondible: bool
    revisable: bool
    descargable: bool
    reabrible: bool
    retirable: bool  # «Retirar respuesta» (por revisar, sin archivo): quien la envió o un Aprobador
    vencimiento: q.Expiry | None  # aceptado con «Vence el»: vence_pronto (0–30 días) o vencido


class SectionOut(BaseModel):
    numero: int
    titulo: str
    requisitos: list[RequirementOut]


class QuestionnaireOut(BaseModel):
    codigo: str
    version: str
    tope_compromiso: date
    secciones: list[SectionOut]
    # «Por revisar» en la ficha: quien solo revisa ve y cuenta solo lo que puede revisar (como su bandeja)
    por_revisar_propios: bool

    @classmethod
    def of(cls, db: Session, view: answers_service.QuestionnaireView) -> "QuestionnaireOut":
        t = view.template
        by_section: dict[int, list[RequirementOut]] = {n: [] for n in t.sections}
        for rv in view.requirements:
            r, s = rv.requirement, rv.submission
            by_section[r.section].append(
                RequirementOut(
                    clave=r.key,
                    nombre=r.short_name,
                    texto=r.text,
                    tema=r.topic,
                    aplica=rv.applies,
                    respuestas_permitidas=[a for a in q.Answer if a in r.answers],
                    exige_archivo=r.file_required,
                    envio=(
                        SubmissionOut.of(db, s, with_files=rv.descargable, retirable_files=rv.retirable_files)
                        if s is not None
                        else None
                    ),
                    respondible=rv.respondible,
                    revisable=rv.revisable,
                    descargable=rv.descargable,
                    reabrible=rv.reabrible,
                    retirable=rv.retirable,
                    vencimiento=rv.expiry,
                )
            )
        return cls(
            codigo=t.code,
            version=t.version,
            tope_compromiso=t.commitment_cap,
            secciones=[SectionOut(numero=n, titulo=title, requisitos=by_section[n]) for n, title in t.sections.items()],
            por_revisar_propios=view.only_own_reviews,
        )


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
    cuestionario: QuestionnaireOut
    # Nombres cortos sin respuesta o rechazados: lo que se pide al contratista. Vacía si quien consulta no gestiona
    # contratistas o el contratista está inactivo (no recibe documentos): sin botones de pedir.
    faltantes: list[str]
    faltantes_ficha: list[str]  # datos de la ficha que faltan para quedar «Completo»
    codigo_pais: str  # para el enlace de WhatsApp (CONTRACTOR_PHONE_COUNTRY_CODE)
    editable: bool  # puede cambiar la ficha, activarla o desactivarla y subir contratos
    contratos_visibles: bool
    contrato_subible: bool  # puede subir un contrato ahora (edita contratistas y este está activo)
    expediente_descargable: bool  # «Descargar expediente» (ve algún documento: un tema o el contrato)
    contratos: list[ContractOut]  # vacía si no los puede ver; el primero es el vigente (inicio más reciente)

    @classmethod
    def of_detail(cls, db: Session, c: Contractor, viewer: User, today: date) -> "ContractorOut":
        a = actor_of(viewer)
        visible = p.can_view_contracts(a)
        view = answers_service.questionnaire(db, viewer, c, today)
        ev = view.evaluation
        return cls(
            **cls.fields_of(c, ev),
            cuestionario=QuestionnaireOut.of(db, view),
            faltantes=ev.to_request if p.can_edit_contractors(a) and c.active else [],
            faltantes_ficha=ev.missing_ficha,
            codigo_pais=get_settings().contractor_phone_country_code,
            editable=p.can_edit_contractors(a),
            contratos_visibles=visible,
            contrato_subible=p.can_edit_contractors(a) and c.active,
            expediente_descargable=p.can_download_dossier(a),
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
    incluir_inactivos: bool = False,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> list[ContractorListOut]:
    rows = service.list_contractors(db, user, include_inactive=incluir_inactivos)
    evals = answers_service.evaluations(db, rows, today)
    return [ContractorListOut.of(c, evals[c.id]) for c in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create(
    body: ContractorIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    c = service.create(db, user, body.fields(), list(body.categorias))
    return ContractorOut.of_detail(db, c, user, today)


# ---------- revisores por tema ----------


class TopicReviewersOut(BaseModel):
    tema: Topic
    revisores: list[PersonRefOut]
    sin_revisor: bool  # nadie asignado puede revisarlo hoy: lo revisa el Aprobador (§11.8)


class ReviewersOut(BaseModel):
    temas: list[TopicReviewersOut]
    candidatos: list[PersonRefOut]  # elegibles: marca de revisor o Aprobador

    @classmethod
    def of(
        cls, assigned: dict[Topic, list[User]], candidates: list[User], uncovered: frozenset[Topic]
    ) -> "ReviewersOut":
        return cls(
            temas=[
                TopicReviewersOut(
                    tema=t,
                    revisores=[PersonRefOut(id=u.id, nombre=u.full_name) for u in assigned[t]],
                    sin_revisor=t in uncovered,
                )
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
    omitidas: int


@router.get("/exportar")
def export_list(
    user: User = Depends(current_user), db: Session = Depends(get_db), today: date = Depends(plant_today_dep)
) -> Response:
    """Excel de todos los contratistas para auditoría (sin datos personales)."""
    data = exports_service.export_list(db, user, today=today)
    return Response(
        data,
        media_type=exports_service.XLSX,
        headers={
            **DOWNLOAD_HEADERS,
            "Content-Disposition": f'attachment; filename="contratistas-{today.isoformat()}.xlsx"',
        },
    )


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
    created, skipped = imports_service.confirm(db, user, lote_id, data=data, accept_skipped=acepta_omitidas)
    return ImportConfirmOut(creados=len(created), omitidas=skipped)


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
    return ContractorOut.of_detail(db, service.get(db, user, contratista_id), user, today)


# ---------- cuestionario: bandeja, resumen, archivos y revisión (§11.5–§11.8) ----------


class ContractorRefOut(BaseModel):
    id: int
    nombre: str


class InboxRequirementOut(BaseModel):
    clave: str
    nombre: str
    texto: str
    tema: Topic
    seccion: int


class InboxItemOut(BaseModel):
    envio: SubmissionOut
    contratista: ContractorRefOut
    requisito: InboxRequirementOut


@router.get("/por-revisar")
def inbox(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[InboxItemOut]:
    """Bandeja: lo de los temas de quien consulta, lo más antiguo primero."""
    return [
        InboxItemOut(
            envio=SubmissionOut.of(db, it.submission, with_files=True),
            contratista=ContractorRefOut(id=it.contractor.id, nombre=it.contractor.name),
            requisito=InboxRequirementOut(
                clave=it.requirement.key,
                nombre=it.requirement.short_name,
                texto=it.requirement.text,
                tema=it.requirement.topic,
                seccion=it.requirement.section,
            ),
        )
        for it in answers_service.inbox(db, user)
    ]


class MyPendingRequirementOut(BaseModel):
    clave: str
    nombre: str
    tema: Topic


class MyPendingItemOut(BaseModel):
    envio_id: int
    contratista: ContractorRefOut
    requisito: MyPendingRequirementOut


class MyPendingOut(BaseModel):
    total: int
    # Los primeros (lo más antiguo primero), sin archivos ni textos: el inicio solo muestra el tema, el requisito y el
    # contratista (mínimo necesario); el resto está en la bandeja
    items: list[MyPendingItemOut]
    incluye_temas_sin_revisor: bool  # coordinador de planta: también lo que ningún revisor asignado puede revisar


MY_PENDING_LISTED = 5


@router.get("/por-revisar/mios")
def my_pending(user: User = Depends(current_user), db: Session = Depends(get_db)) -> MyPendingOut:
    """«Por revisar» del inicio (fase 11): la regla del aviso diario (`pending_items_for`), solo lectura. Sin el
    permiso, vacío (no 403): la web solo lo pide con `permisos.revisa_contratistas_inicio`."""
    items = answers_service.pending_items_for(db, user)
    return MyPendingOut(
        total=len(items),
        items=[
            MyPendingItemOut(
                envio_id=it.submission.id,
                contratista=ContractorRefOut(id=it.contractor.id, nombre=it.contractor.name),
                requisito=MyPendingRequirementOut(
                    clave=it.requirement.key, nombre=it.requirement.short_name, tema=it.requirement.topic
                ),
            )
            for it in items[:MY_PENDING_LISTED]
        ],
        incluye_temas_sin_revisor=p.is_plant_coordinator(actor_of(user)),
    )


class CategorySummaryOut(BaseModel):
    categoria: Category
    completos: int
    con_compromisos: int
    pendientes: int


class TopicPendingOut(BaseModel):
    tema: Topic
    por_revisar: int


class CommitmentsSummaryOut(BaseModel):
    """Compromisos de contratistas como plan de acción (§11.10): acciones abiertas, por vencer y vencidas."""

    abiertos: int
    por_vencer: int
    vencidos: int
    plan_id: int | None  # solo si quien consulta puede ver el plan


class SummaryOut(BaseModel):
    categorias: list[CategorySummaryOut]
    temas: list[TopicPendingOut]
    compromisos: CommitmentsSummaryOut


@router.get("/resumen")
def summary(
    user: User = Depends(current_user), db: Session = Depends(get_db), today: date = Depends(plant_today_dep)
) -> SummaryOut:
    s = answers_service.summary(db, user, today)
    return SummaryOut(
        categorias=[
            CategorySummaryOut(
                categoria=c.category, completos=c.completos, con_compromisos=c.con_compromisos, pendientes=c.pendientes
            )
            for c in s.categories
        ],
        temas=[TopicPendingOut(tema=t, por_revisar=n) for t, n in s.by_topic.items()],
        compromisos=_commitments_summary(db, user, today),
    )


def _commitments_summary(db: Session, user: User, today: date) -> CommitmentsSummaryOut:
    c = commitments_service.summary(db, user, today)
    return CommitmentsSummaryOut(abiertos=c.open, por_vencer=c.due_soon, vencidos=c.overdue, plan_id=c.plan_id)


class CommitmentsResponsibleOut(BaseModel):
    responsable: PersonRefOut | None
    candidatos: list[PersonRefOut]  # gestores activos (nunca el admin)
    plan_id: int | None

    @classmethod
    def of(cls, v: commitments_service.ResponsibleView) -> "CommitmentsResponsibleOut":
        def ref(u: User) -> PersonRefOut:
            return PersonRefOut(id=u.id, nombre=u.full_name)

        return cls(
            responsable=ref(v.responsible) if v.responsible else None,
            candidatos=[ref(u) for u in v.candidates],
            plan_id=v.plan_id,
        )


class CommitmentsResponsibleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usuario_id: int | None


@router.get("/compromisos/responsable")
def commitments_responsible(
    user: User = Depends(current_user), db: Session = Depends(get_db)
) -> CommitmentsResponsibleOut:
    """Responsable de los compromisos (Aprobador, en «Revisores por tema»)."""
    return CommitmentsResponsibleOut.of(commitments_service.responsible_view(db, user))


@router.put("/compromisos/responsable")
def set_commitments_responsible(
    body: CommitmentsResponsibleIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> CommitmentsResponsibleOut:
    """Elegir la gestora: crea si falta el departamento «Contratistas» y el plan de compromisos (§11.10)."""
    v = commitments_service.set_responsible(db, user, body.usuario_id, today=today)
    return CommitmentsResponsibleOut.of(v)


@router.get("/archivos/{archivo_id}")
def requirement_file(
    archivo_id: int, vista: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> FileResponse:
    """Descarga o vista previa (`?vista=true`, se audita como `view`): siempre como adjunto; la web lo lee como
    blob y lo dibuja (PDF en canvas, imagen con blob:), sin relajar la CSP."""
    d = answers_service.open_file(db, user, archivo_id, view=vista)
    return file_download(d.path, d.mime_type, d.file_name)


@router.delete("/archivos/{archivo_id}")
def withdraw_requirement_file(
    archivo_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    """Quitar un archivo subido por error (envío por revisar; fase 11). Si era el último, el requisito vuelve a «Lo que
    falta». Devuelve la ficha."""
    cid = answers_service.withdraw_file(db, user, archivo_id)
    return ContractorOut.of_detail(db, service.get(db, user, cid), user, today)


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(max_length=2000)


class AcceptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vence: date | None = None  # «Vence el» de un «Sí» (opcional; corrige el que se indicó al subir)


class ReopenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(max_length=2000)


@router.post("/envios/{envio_id}/aceptar")
def accept(
    envio_id: int,
    body: AcceptIn | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> SubmissionOut:
    vence = body.vence if body is not None else None
    s = answers_service.review(db, user, envio_id, accept=True, expires_on=vence, today=today)
    return SubmissionOut.of(db, s, with_files=True)


@router.post("/envios/{envio_id}/rechazar")
def reject(
    envio_id: int,
    body: RejectIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> SubmissionOut:
    s = answers_service.review(db, user, envio_id, accept=False, comment=body.motivo, today=today)
    return SubmissionOut.of(db, s, with_files=True)


@router.post("/envios/{envio_id}/reabrir")
def reopen(
    envio_id: int,
    body: ReopenIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> SubmissionOut:
    """Reabrir un requisito aceptado (Aprobador, con motivo): vuelve a «falta» (etapa 2, 2026-12-08)."""
    s = answers_service.reopen(db, user, envio_id, reason=body.motivo, today=today)
    return SubmissionOut.of(db, s, with_files=True)


@router.post("/envios/{envio_id}/retirar")
def withdraw_submission(
    envio_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    """Retirar una respuesta por revisar sin archivo («Sí» sin archivo, «No», «N/A»; fase 11). Devuelve la ficha."""
    cid = answers_service.withdraw_submission(db, user, envio_id)
    return ContractorOut.of_detail(db, service.get(db, user, cid), user, today)


class AnswerIn(BaseModel):
    """«No» con `compromiso`, «N/A» con `nota` (explicación) o «Sí» sin archivo con `nota` (observación). Los
    archivos de un «Sí» van por `/archivos`."""

    model_config = ConfigDict(extra="forbid")
    respuesta: q.Answer
    compromiso: date | None = None
    nota: str | None = Field(None, max_length=2000)


@router.post("/{contratista_id}/requisitos/{clave}/respuesta")
def answer(
    contratista_id: int,
    clave: str,
    body: AnswerIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    answers_service.answer(
        db, user, contratista_id, clave, answer=body.respuesta, commitment=body.compromiso, note=body.nota, today=today
    )
    return ContractorOut.of_detail(db, service.get(db, user, contratista_id), user, today)


@router.post("/{contratista_id}/requisitos/{clave}/archivos", status_code=status.HTTP_201_CREATED)
def upload_requirement_file(
    contratista_id: int,
    clave: str,
    archivo: UploadFile = File(...),
    vence: date | None = Form(None),  # «Vence el» (opcional): licencias, patente, DPI, RTU…
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    """Un archivo por petición (la web sube varios uno tras otro): el tope de cuerpo es el de una evidencia."""
    answers_service.upload_file(
        db, user, contratista_id, clave, archivo.file, archivo.filename, expires_on=vence, today=today
    )
    return ContractorOut.of_detail(db, service.get(db, user, contratista_id), user, today)


# ---------- un contratista ----------


@router.get("/{contratista_id}/expediente")
def dossier(
    contratista_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> FileResponse:
    """Expediente ZIP para auditoría: documentos aceptados que quien descarga ya puede ver, contrato vigente y resumen.
    Archivo temporal: se borra al terminar de enviarlo."""
    d = exports_service.dossier(db, user, contratista_id, today=today)
    return StreamingResponse(
        exports_service.stream_and_delete(d.path),
        media_type=exports_service.ZIP,
        headers={**DOWNLOAD_HEADERS, "Content-Disposition": f'attachment; filename="{d.file_name}"'},
    )


@router.get("/{contratista_id}")
def detail(
    contratista_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    return ContractorOut.of_detail(db, service.get(db, user, contratista_id), user, today)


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
    c = service.update(db, user, c, body.fields(), cats, today=today)
    return ContractorOut.of_detail(db, c, user, today)


@router.post("/{contratista_id}/desactivar")
def deactivate(
    contratista_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    c = service.set_active(db, user, service.get(db, user, contratista_id), False, today=today)
    return ContractorOut.of_detail(db, c, user, today)


@router.post("/{contratista_id}/reactivar")
def reactivate(
    contratista_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ContractorOut:
    c = service.set_active(db, user, service.get(db, user, contratista_id), True, today=today)
    return ContractorOut.of_detail(db, c, user, today)

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.config import plant_date
from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.domain.completion import NOTE_MAX
from app.domain.condition import Status
from app.domain.dates import shortcut_due_date
from app.domain.workflow import requires_comment
from app.file_types import LABELS, MIME
from app.models import Action, Department, Plan, User
from app.services import actions as service
from app.services import indicators
from app.validation_errors import ReglaInvalida

router = APIRouter(tags=["acciones"])

FindingType = Literal["nc_mayor", "nc_menor", "observacion", "nc_interna", "mejora"]
Priority = Literal["alta", "media", "baja"]
Months = Literal[1, 2, 3]
Target = Literal["pendiente", "en_progreso", "en_revision", "completada", "cancelada"]

# Nombre del campo en la API -> columna del modelo
API_FIELDS = {
    "hallazgo": "finding",
    "accion": "action_text",
    "evidencia_esperada": "expected_evidence",
    "tipo_hallazgo": "finding_type",
    "prioridad": "priority",
    "distrito": "district",
    "finca": "farm",
    "categoria": "category",
    "area": "area",
    "fecha_inicio": "start_date",
    "fecha_limite": "due_date",
    "responsable_id": "responsible_id",
}
# Campos que aceptan null (vaciarlos); en los demás null se ignora
NULLABLE = {
    "hallazgo",
    "evidencia_esperada",
    "tipo_hallazgo",
    "distrito",
    "finca",
    "categoria",
    "area",
    "fecha_inicio",
    "responsable_id",
}


MIME_LABELS = {mime: LABELS[kind] for kind, mime in MIME.items()}


class PersonOut(BaseModel):
    id: int
    nombre: str


class DepartmentRefOut(BaseModel):
    id: int
    codigo: str
    nombre: str
    tipo: str  # "areas" o "infraestructura": en qué tablero salen sus planes (reglas-negocio §4.1)

    @classmethod
    def of(cls, d: Department) -> "DepartmentRefOut":
        return cls(id=d.id, codigo=d.code, nombre=d.name, tipo=d.kind)


class EvidenceOut(BaseModel):
    """Estado y fecha para todos los que ven la acción. Nombre, tipo, tamaño, quién la subió, quién la revisó y el
    comentario solo para quien puede descargarla (`descargable`); para los demás van en null (§2.4)."""

    id: int
    estado_revision: str
    subida_el: datetime  # UTC
    fecha_subida: date  # en la zona de la planta, para mostrar
    descargable: bool
    retirable: bool
    nombre_archivo: str | None = None
    tipo: str | None = None
    tamano: int | None = None
    subida_por: PersonOut | None = None
    revisada_por: PersonOut | None = None
    revisada_el: datetime | None = None
    fecha_revision: date | None = None  # en la zona de la planta
    comentario_revision: str | None = None

    @classmethod
    def of(cls, view: service.EvidenceView) -> "EvidenceOut":
        ev = view.evidence
        out = cls(
            id=ev.id,
            estado_revision=ev.review_status,
            subida_el=ev.uploaded_at,
            fecha_subida=plant_date(ev.uploaded_at),
            descargable=view.descargable,
            retirable=view.retirable,
        )
        if view.descargable:
            out.nombre_archivo = ev.file_name
            out.tipo = MIME_LABELS.get(ev.mime_type)
            out.tamano = ev.size_bytes
            out.subida_por = PersonOut(id=ev.uploader.id, nombre=ev.uploader.full_name)
            if ev.reviewer is not None:
                out.revisada_por = PersonOut(id=ev.reviewer.id, nombre=ev.reviewer.full_name)
            out.revisada_el = ev.reviewed_at
            out.fecha_revision = plant_date(ev.reviewed_at) if ev.reviewed_at else None
            out.comentario_revision = ev.review_comment
        return out


class TransitionOptionOut(BaseModel):
    destino: str
    comentario_obligatorio: bool
    pide_cumplimiento: bool  # "Marcar cumplida": la web pide fecha de cumplimiento y la nota "Cómo se verificó"


class ActionOut(BaseModel):
    """Con lo que el usuario actual puede hacer (`actions.capabilities`): la UI solo oculta lo que no aplica."""

    id: int
    plan_id: int
    seq: int
    hallazgo: str | None
    accion: str
    evidencia_esperada: str | None
    tipo_hallazgo: str | None
    prioridad: str
    distrito: str | None
    finca: str | None
    categoria: str | None
    area: str | None
    responsable: PersonOut | None
    fecha_inicio: date | None
    fecha_limite: date
    fecha_limite_original: date
    pasa_fin_plan: bool  # fecha límite posterior a la fecha de finalización del plan (se guarda; la web lo advierte)
    estado: str
    avance: int | None
    fecha_envio: date | None
    fecha_cierre: date | None  # fecha de cumplimiento (la que cuenta para "a tiempo / tarde")
    nota_cumplimiento: str | None  # "Cómo se verificó"; null si no hay o si no la puede ver (como las evidencias)
    transiciones_disponibles: list[TransitionOptionOut]
    editable: bool
    avance_editable: bool
    responsable_editable: bool
    evidencia_subible: bool  # §2.4: solo el responsable, plan activo, acción pendiente o en progreso
    evidencias: list[EvidenceOut]
    # Calculados en cada respuesta, nunca guardados (reglas-negocio §3)
    condicion: str
    dias_restantes: int | None  # negativo = días de atraso; null si está cerrada
    avance_esperado: float | None  # 0..1, columna K del Excel; null si está cerrada

    @classmethod
    def of(cls, a: Action, caps: service.Caps, today: date) -> "ActionOut":
        t = indicators.timing(a, today)
        return cls(
            id=a.id,
            plan_id=a.plan_id,
            seq=a.seq,
            hallazgo=a.finding,
            accion=a.action_text,
            evidencia_esperada=a.expected_evidence,
            tipo_hallazgo=a.finding_type,
            prioridad=a.priority,
            distrito=a.district,
            finca=a.farm,
            categoria=a.category,
            area=a.area,
            responsable=PersonOut(id=a.responsible.id, nombre=a.responsible.full_name) if a.responsible else None,
            fecha_inicio=a.start_date,
            fecha_limite=a.due_date,
            fecha_limite_original=a.original_due_date,
            pasa_fin_plan=a.plan.end_date is not None and a.due_date > a.plan.end_date,
            estado=a.status,
            avance=a.progress_pct,
            fecha_envio=a.submitted_at,
            fecha_cierre=a.completed_at,
            nota_cumplimiento=a.completion_note if caps.nota_visible else None,
            transiciones_disponibles=[
                TransitionOptionOut(
                    destino=t.value,
                    comentario_obligatorio=requires_comment(Status(a.status), t),
                    pide_cumplimiento=caps.marcar_cumplida and t == Status.COMPLETADA,
                )
                for t in caps.transiciones
            ],
            editable=caps.editable,
            avance_editable=caps.avance_editable,
            responsable_editable=caps.responsable_editable,
            evidencia_subible=caps.evidencia_subible,
            evidencias=[EvidenceOut.of(v) for v in caps.evidencias],
            condicion=t.condicion.value,
            dias_restantes=t.dias_restantes,
            avance_esperado=t.avance_esperado,
        )

    @classmethod
    def one(cls, db: Session, user: User, a: Action, today: date) -> "ActionOut":
        db.refresh(a)
        return cls.of(a, service.capabilities(db, user, [a])[a.id], today)

    @classmethod
    def many(cls, db: Session, user: User, actions: list[Action], today: date) -> list["ActionOut"]:
        caps = service.capabilities(db, user, actions)
        return [cls.of(a, caps[a.id], today) for a in actions]


class PlanRefOut(BaseModel):
    id: int
    titulo: str
    estado: str
    departamento: DepartmentRefOut

    @classmethod
    def of(cls, p: Plan) -> "PlanRefOut":
        return cls(id=p.id, titulo=p.title, estado=p.status, departamento=DepartmentRefOut.of(p.department))


class ActionWithPlanOut(ActionOut):
    plan: PlanRefOut


def _with_plan(db: Session, user: User, actions: list[Action], today: date) -> list[ActionWithPlanOut]:
    return [
        ActionWithPlanOut(**out.model_dump(), plan=PlanRefOut.of(a.plan))
        for a, out in zip(actions, ActionOut.many(db, user, actions, today), strict=True)
    ]


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accion: str = Field(min_length=1, max_length=5000)
    hallazgo: str | None = Field(None, max_length=5000)
    evidencia_esperada: str | None = Field(None, max_length=5000)
    tipo_hallazgo: FindingType | None = None
    prioridad: Priority = "media"
    distrito: str | None = Field(None, max_length=100)  # el servicio además colapsa espacios
    finca: str | None = Field(None, max_length=100)
    categoria: str | None = Field(None, max_length=100)
    area: str | None = Field(None, max_length=100)
    responsable_id: int | None = None
    fecha_inicio: date | None = None
    fecha_limite: date | None = None
    plazo_meses: Months | None = None  # atajo +1/+2/+3 meses desde fecha_inicio o hoy en la planta

    @model_validator(mode="after")
    def _date_or_shortcut(self) -> "ActionIn":
        if (self.fecha_limite is None) == (self.plazo_meses is None):
            raise ReglaInvalida("Indica la fecha límite o un atajo de plazo (+1, +2 o +3 meses), no ambos")
        return self


class ActionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")  # fecha_limite_original, estado… no se editan aquí

    accion: str | None = Field(None, min_length=1, max_length=5000)
    hallazgo: str | None = Field(None, max_length=5000)
    evidencia_esperada: str | None = Field(None, max_length=5000)
    tipo_hallazgo: FindingType | None = None
    prioridad: Priority | None = None
    distrito: str | None = Field(None, max_length=100)  # el servicio además colapsa espacios
    finca: str | None = Field(None, max_length=100)
    categoria: str | None = Field(None, max_length=100)
    area: str | None = Field(None, max_length=100)
    responsable_id: int | None = None
    fecha_inicio: date | None = None
    fecha_limite: date | None = None
    motivo: str | None = Field(None, max_length=1000)  # obligatorio si cambia fecha_limite


class ProgressIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    avance: int = Field(ge=0, le=100)


class TransitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destino: Target
    comentario: str | None = Field(None, max_length=2000)  # obligatorio al rechazar, cancelar, reabrir y reactivar
    # Solo al marcar cumplida (decisión del cliente, 2026-11-28): fecha de cumplimiento (por defecto hoy en la planta)
    # y "Cómo se verificó". El servicio valida la fecha (ni futura ni anterior al inicio del plan).
    fecha_cumplimiento: date | None = None
    nota: str | None = Field(None, max_length=NOTE_MAX)


class ShortcutOut(BaseModel):
    fecha_limite: date
    hoy_planta: date


@router.get("/api/v1/actions/plazo-sugerido")
def suggested_due_date(
    meses: int = Query(ge=1, le=3, description="Atajo +1, +2 o +3 meses"),
    inicio: date | None = Query(None, description="Fecha de inicio; si falta, hoy en la planta"),
    _: User = Depends(current_user),
    today: date = Depends(plant_today_dep),
) -> ShortcutOut:
    return ShortcutOut(fecha_limite=shortcut_due_date(inicio, today=today, months=meses), hoy_planta=today)


@router.get("/api/v1/actions/mias")
def my_actions(
    user: User = Depends(current_user), db: Session = Depends(get_db), today: date = Depends(plant_today_dep)
) -> list[ActionWithPlanOut]:
    """Acciones abiertas del usuario actual en planes activos que puede ver."""
    return _with_plan(db, user, service.list_mine(db, user), today)


@router.get("/api/v1/actions/por-revisar")
def actions_to_review(
    user: User = Depends(current_user), db: Session = Depends(get_db), today: date = Depends(plant_today_dep)
) -> list[ActionWithPlanOut]:
    """Acciones en revisión que el usuario actual puede aprobar o rechazar."""
    return _with_plan(db, user, service.list_to_review(db, user), today)


@router.post("/api/v1/plans/{plan_id}/actions", status_code=status.HTTP_201_CREATED)
def create_action(
    plan_id: int,
    body: ActionIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ActionOut:
    action = service.create(
        db,
        user,
        plan_id,
        today=today,
        action_text=body.accion,
        due_date=body.fecha_limite,
        months=body.plazo_meses,
        finding=body.hallazgo,
        expected_evidence=body.evidencia_esperada,
        finding_type=body.tipo_hallazgo,
        priority=body.prioridad,
        district=body.distrito,
        farm=body.finca,
        category=body.categoria,
        area=body.area,
        start_date=body.fecha_inicio,
        responsible_id=body.responsable_id,
    )
    return ActionOut.one(db, user, action, today)


@router.patch("/api/v1/actions/{action_id}")
def update_action(
    action_id: int,
    body: ActionPatch,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ActionOut:
    sent = body.model_dump(exclude_unset=True)
    changes = {API_FIELDS[k]: v for k, v in sent.items() if k in API_FIELDS and (v is not None or k in NULLABLE)}
    return ActionOut.one(db, user, service.update(db, user, action_id, changes, reason=body.motivo), today)


@router.patch("/api/v1/actions/{action_id}/avance")
def update_progress(
    action_id: int,
    body: ProgressIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ActionOut:
    return ActionOut.one(db, user, service.update_progress(db, user, action_id, body.avance), today)


@router.post("/api/v1/actions/{action_id}/transicion")
def transition_action(
    action_id: int,
    body: TransitionIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ActionOut:
    action = service.transition(
        db,
        user,
        action_id,
        Status(body.destino),
        comment=body.comentario,
        today=today,
        completed_on=body.fecha_cumplimiento,
        note=body.nota,
    )
    return ActionOut.one(db, user, action, today)

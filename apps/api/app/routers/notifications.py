"""Campana de avisos (reglas-negocio §5.5). Cada usuario solo ve y marca los suyos; los de otro → 404.

El texto de la acción, el plan y el departamento se calculan al leer y solo si el usuario todavía ve el plan
(`plans.can_view`, la misma regla del detalle); si no, `disponible = false` y la web muestra "Acción no disponible".
Marcar como leído no se audita (excepción de §5.6).
"""

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.domain.alerts import EXPIRY_KINDS, NoticeKind
from app.models import Notification, User
from app.services import contractor_expiries
from app.services import notifications as service

router = APIRouter(prefix="/api/v1/notificaciones", tags=["notificaciones"])


class NotificationOut(BaseModel):
    id: int
    tipo: str
    creado: datetime  # UTC
    leido: bool
    disponible: bool
    enlace: str
    plan_id: int | None
    accion_id: int | None
    departamento: str | None
    plan_titulo: str | None
    seq: int | None
    fecha_limite: date | None
    texto_accion: str | None
    cantidad: int | None  # asignadas_plan y fechas_cambiadas: cuántas acciones; contratistas_por_revisar: documentos

    @classmethod
    def of(cls, item: service.BellItem) -> "NotificationOut":
        n = item.notification
        plan, action = (n.plan, n.action) if item.visible else (None, None)
        acciones = (n.data or {}).get("acciones")
        documentos = (n.data or {}).get("documentos") if n.kind == NoticeKind.CONTRATISTAS_POR_REVISAR else None
        return cls(
            id=n.id,
            tipo=n.kind,
            creado=n.created_at.replace(tzinfo=UTC),
            leido=n.read_at is not None,
            disponible=item.visible,
            enlace=service.link(n),
            plan_id=n.plan_id,
            accion_id=n.action_id,
            departamento=plan.department.name if plan else None,
            plan_titulo=plan.title if plan else None,
            seq=action.seq if action else None,
            fecha_limite=action.due_date
            if action
            else (
                _notice_due_date(n) if plan else contractor_expiries.notice_date(n) if n.kind in EXPIRY_KINDS else None
            ),
            texto_accion=item.action_text,
            cantidad=len(acciones)
            if item.visible and isinstance(acciones, list)
            else (documentos if isinstance(documentos, int) else None),
        )


def _notice_due_date(n: Notification) -> date | None:
    """Aviso de plan al reprogramar en bloque: la fecha nueva que lleva en `data` (sin acción propia)."""
    value = (n.data or {}).get("due_date") if n.action_id is None else None
    return date.fromisoformat(value) if isinstance(value, str) else None


class BellOut(BaseModel):
    no_leidas: int
    avisos: list[NotificationOut]


class UnreadOut(BaseModel):
    no_leidas: int


@router.get("")
def list_mine(
    limite: int = Query(20, ge=1, le=service.MAX_LIST),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> BellOut:
    items = service.list_mine(db, user, limit=limite)
    return BellOut(no_leidas=service.unread_count(db, user), avisos=[NotificationOut.of(i) for i in items])


@router.get("/no-leidas")
def unread(user: User = Depends(current_user), db: Session = Depends(get_db)) -> UnreadOut:
    return UnreadOut(no_leidas=service.unread_count(db, user))


@router.post("/{aviso_id}/leido", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(aviso_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    service.mark_read(db, user, aviso_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/leer-todos")
def mark_all_read(user: User = Depends(current_user), db: Session = Depends(get_db)) -> UnreadOut:
    service.mark_all_read(db, user)
    return UnreadOut(no_leidas=0)

"""Evidencias de las acciones (docs/reglas-negocio.md §2.4): subir, listar, descargar y retirar.

- Sube solo el responsable actual, con el plan activo y la acción pendiente o en progreso (`can_upload_evidence`).
  El permiso se comprueba sin bloqueo ANTES de copiar el archivo al almacenamiento (Starlette ya recibió el
  multipart en un temporal: el tope previo al cuerpo es el del middleware y el del proxy); luego se guarda en el
  almacenamiento (sin bloqueos: E/S de disco) y por último se bloquea plan -> acción -> sus evidencias (orden de
  app/services/actions.py), se revalida todo con las filas releídas y se inserta. Orden archivo -> BD: si algo
  falla, `Staged` borra el archivo.
- Máximo `EVIDENCE_MAX_PENDING` pendientes por acción; el mismo archivo (sha256) ya pendiente → 409.
- Descarga (`can_download_evidence`): cada descarga queda en audit_log. Fuera de alcance → 404, como planes y
  acciones; visible sin permiso → 403.
- Retiro (`can_withdraw_evidence`): borra la fila (con audit_log) y, tras el commit, el archivo. Si el borrado del
  archivo falla queda un huérfano, nunca una fila sin archivo.
- audit_log lleva id, acción, tipo, tamaño y sha256: NUNCA el nombre del archivo (puede traer datos personales).
"""

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import storage
from app.config import evidences_enabled, get_settings, utcnow
from app.domain import permissions as p
from app.domain.plans import PlanStatus
from app.file_types import EVIDENCE_KINDS, EXTENSIONS, LABELS, MIME, safe_display_name
from app.models import Action, Evidence, Plan, User
from app.services import audit
from app.services.actions import NOT_FOUND as ACTION_NOT_FOUND
from app.services.actions import EvidenceView, evidence_view
from app.services.actors import actor_of
from app.services.errors import Conflict, Forbidden, NotFound

NOT_FOUND = "Evidencia no encontrada"
FILE_MISSING = "El archivo de la evidencia no está disponible"
DUPLICATE = "Este archivo ya está adjunto a la acción"
DISABLED = "Las evidencias están desactivadas: un aprobador marca la acción como cumplida"


# ---------- comprobaciones ----------


def _visible(a: p.Actor, plan: Plan) -> bool:
    return p.can_view_department(a, plan.department_id)


def _check_upload(a: p.Actor, actor: User, plan: Plan, action: Action) -> None:
    """Mismas reglas que `can_upload_evidence`, con el mensaje de lo que falla (403 / 409)."""
    own = action.responsible_id == actor.id
    if p.can_upload_evidence(
        a,
        department_id=plan.department_id,
        actor_is_responsible=own,
        action_status=action.status,
        plan_status=plan.status,
    ):
        return
    if not own or not a.active:
        raise Forbidden("Solo el responsable de la acción puede subir evidencias")
    if plan.status != PlanStatus.ACTIVO:
        raise Conflict("Solo se suben evidencias en acciones de un plan activo")
    raise Conflict("Solo se suben evidencias mientras la acción está pendiente o en progreso")


def _check_withdraw(a: p.Actor, actor: User, plan: Plan, action: Action, ev: Evidence) -> None:
    uploader = ev.uploaded_by == actor.id
    if p.can_withdraw_evidence(
        a,
        department_id=plan.department_id,
        actor_is_uploader=uploader,
        review_status=ev.review_status,
        action_status=action.status,
        plan_status=plan.status,
    ):
        return
    if not uploader:
        raise Forbidden("Solo quien subió la evidencia puede retirarla")
    if ev.review_status != "pendiente":
        raise Conflict("Una evidencia revisada no se puede retirar")
    raise Conflict("La evidencia ya se envió a revisión o la acción está cerrada: no se puede retirar")


def _locked_evidences(db: Session, action_id: int) -> list[Evidence]:
    return list(
        db.scalars(
            select(Evidence)
            .where(Evidence.action_id == action_id)
            .order_by(Evidence.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )


def _diff(ev: Evidence) -> dict:
    """Lo que se audita de una evidencia: nunca el nombre del archivo ni la clave de almacenamiento."""
    return {"action_id": ev.action_id, "mime_type": ev.mime_type, "size_bytes": ev.size_bytes, "sha256": ev.sha256}


# ---------- subir ----------


def _ensure_enabled_for_write() -> None:
    if not evidences_enabled():
        raise Conflict(DISABLED)


def _ensure_enabled_for_read() -> None:
    if not evidences_enabled():
        raise NotFound(NOT_FOUND)


def upload(db: Session, actor: User, action_id: int, src: BinaryIO, file_name: str | None) -> Evidence:
    """Guarda el archivo y crea la evidencia `pendiente`. Con commit. No cambia el estado de la acción: el
    responsable la envía a revisión después."""
    _ensure_enabled_for_write()
    action = db.get(Action, action_id)
    a = actor_of(actor)
    if action is None or not _visible(a, action.plan):
        raise NotFound(ACTION_NOT_FOUND)
    _check_upload(a, actor, action.plan, action)  # aviso temprano: de quien no puede subir no se guarda nada

    settings = get_settings()
    with storage.stage(src, max_bytes=settings.evidence_max_bytes, allowed=EVIDENCE_KINDS) as staged:
        plan = db.get(Plan, action.plan_id, with_for_update=True, populate_existing=True)
        db.refresh(action, with_for_update=True)
        _check_upload(a, actor, plan, action)  # de nuevo con las filas bloqueadas
        pending = [ev for ev in _locked_evidences(db, action.id) if ev.review_status == "pendiente"]
        if any(ev.sha256 == staged.sha256 for ev in pending):
            raise Conflict(DUPLICATE)
        if len(pending) >= settings.evidence_max_pending:
            raise Conflict(
                f"La acción ya tiene {settings.evidence_max_pending} evidencias pendientes: retira alguna antes de "
                "subir otra"
            )
        ev = Evidence(
            action_id=action.id,
            file_name=safe_display_name(file_name, staged.kind),
            storage_key=staged.key,
            mime_type=MIME[staged.kind],
            size_bytes=staged.size,
            sha256=staged.sha256,
            uploaded_by=actor.id,
            uploaded_at=utcnow(),
            review_status="pendiente",
        )
        db.add(ev)
        db.flush()
        audit.record(db, entity="evidence", entity_id=ev.id, event="create", user_id=actor.id, diff=_diff(ev))
        db.commit()
        staged.keep()
    return ev


# ---------- listar ----------


def list_for_action(db: Session, actor: User, action_id: int) -> list[EvidenceView]:
    _ensure_enabled_for_read()
    action = db.get(Action, action_id)
    a = actor_of(actor)
    if action is None or not _visible(a, action.plan):
        raise NotFound(ACTION_NOT_FOUND)
    rows = db.scalars(select(Evidence).where(Evidence.action_id == action.id).order_by(Evidence.id))
    return [evidence_view(a, actor, action.plan, action, ev) for ev in rows]


# ---------- descargar ----------


@dataclass(frozen=True)
class Download:
    path: Path
    mime_type: str
    file_name: str


def open_for_download(db: Session, actor: User, evidence_id: int) -> Download:
    """Comprueba el permiso y que el archivo exista, y registra la descarga (con commit)."""
    _ensure_enabled_for_read()
    ev = db.get(Evidence, evidence_id)
    a = actor_of(actor)
    if ev is None or not _visible(a, ev.action.plan):
        raise NotFound(NOT_FOUND)
    view = evidence_view(a, actor, ev.action.plan, ev.action, ev)
    if not view.descargable:
        raise Forbidden("No tienes permiso para descargar esta evidencia")
    if not storage.exists(ev.storage_key):
        raise NotFound(FILE_MISSING)
    audit.record(
        db, entity="evidence", entity_id=ev.id, event="download", user_id=actor.id, diff={"action_id": ev.action_id}
    )
    db.commit()
    return Download(path=storage.path_for(ev.storage_key), mime_type=ev.mime_type, file_name=ev.file_name)


# ---------- retirar ----------


def withdraw(db: Session, actor: User, evidence_id: int) -> Action:
    """Borra una evidencia pendiente (fila y archivo). Con commit. Devuelve la acción."""
    _ensure_enabled_for_write()
    ev = db.get(Evidence, evidence_id)
    a = actor_of(actor)
    if ev is None or not _visible(a, ev.action.plan):
        raise NotFound(NOT_FOUND)
    action = ev.action
    plan = db.get(Plan, action.plan_id, with_for_update=True, populate_existing=True)
    db.refresh(action, with_for_update=True)
    ev = next((x for x in _locked_evidences(db, action.id) if x.id == evidence_id), None)
    if ev is None:  # otra petición la retiró mientras se esperaba el cerrojo
        raise NotFound(NOT_FOUND)
    _check_withdraw(a, actor, plan, action, ev)
    key, diff = ev.storage_key, _diff(ev)
    db.delete(ev)
    audit.record(db, entity="evidence", entity_id=evidence_id, event="withdraw", user_id=actor.id, diff=diff)
    db.commit()
    storage.delete(key)
    return action


# ---------- límites para la interfaz ----------


@dataclass(frozen=True)
class Limits:
    tipos: list[dict]
    accept: str
    max_mb: int
    max_pendientes: int


def limits() -> Limits:
    if not evidences_enabled():
        raise NotFound(DISABLED)
    settings = get_settings()
    kinds = [k for k in LABELS if k in EVIDENCE_KINDS]
    tipos = [{"tipo": LABELS[k], "extensiones": list(EXTENSIONS[k]), "mime": MIME[k]} for k in kinds]
    accept = ",".join([*(e for k in kinds for e in EXTENSIONS[k]), *(MIME[k] for k in kinds)])
    return Limits(
        tipos=tipos, accept=accept, max_mb=settings.evidence_max_mb, max_pendientes=settings.evidence_max_pending
    )

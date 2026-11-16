"""Evidencias (reglas-negocio §2.4). Router delgado: permisos y reglas en app/services/evidences.py."""

from datetime import date

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, plant_today_dep
from app.models import User
from app.routers.actions import ActionOut, EvidenceOut
from app.services import evidences as service

router = APIRouter(tags=["evidencias"])

UPLOAD_PATH = "/api/v1/actions/{action_id}/evidencias"
# Cabeceras de toda descarga de archivos subidos (evidencias y original del importador).
DOWNLOAD_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}


def file_download(path, mime_type: str, file_name: str) -> FileResponse:
    """Siempre como adjunto, con el tipo validado al subir; nunca se sirve la carpeta como estáticos."""
    return FileResponse(
        path,
        media_type=mime_type,
        filename=file_name,
        content_disposition_type="attachment",
        headers=DOWNLOAD_HEADERS,
    )


class FileTypeOut(BaseModel):
    tipo: str
    extensiones: list[str]
    mime: str


class LimitsOut(BaseModel):
    tipos: list[FileTypeOut]
    accept: str  # valor para <input type="file" accept>
    max_mb: int
    max_pendientes: int


@router.get("/api/v1/evidences/limites")
def limits(_: User = Depends(current_user)) -> LimitsOut:
    lim = service.limits()
    return LimitsOut(
        tipos=[FileTypeOut(**t) for t in lim.tipos],
        accept=lim.accept,
        max_mb=lim.max_mb,
        max_pendientes=lim.max_pendientes,
    )


@router.post(UPLOAD_PATH, status_code=status.HTTP_201_CREATED)
def upload(
    action_id: int,
    archivo: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ActionOut:
    """Sube una evidencia (multipart `archivo`). El tipo se decide por el contenido. Devuelve la acción."""
    ev = service.upload(db, user, action_id, archivo.file, archivo.filename)
    return ActionOut.one(db, user, ev.action, today)


@router.get(UPLOAD_PATH)
def list_evidences(
    action_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> list[EvidenceOut]:
    return [EvidenceOut.of(v) for v in service.list_for_action(db, user, action_id)]


@router.get("/api/v1/evidences/{evidence_id}/descarga")
def download(evidence_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> FileResponse:
    d = service.open_for_download(db, user, evidence_id)
    return file_download(d.path, d.mime_type, d.file_name)


@router.delete("/api/v1/evidences/{evidence_id}")
def withdraw(
    evidence_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    today: date = Depends(plant_today_dep),
) -> ActionOut:
    """Retira una evidencia pendiente (solo quien la subió, antes de enviarla a revisión). Devuelve la acción."""
    return ActionOut.one(db, user, service.withdraw(db, user, evidence_id), today)

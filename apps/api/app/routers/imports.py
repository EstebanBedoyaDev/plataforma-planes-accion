from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.deps import current_user, plant_today_dep
from app.models import User
from app.services import imports as service

router = APIRouter(prefix="/api/v1/imports", tags=["importador"])

MAX_UPLOAD = 10 * 1024 * 1024
EXTENSIONS = (".xlsx", ".xlsm")


async def read_upload(archivo: UploadFile) -> bytes:
    if not (archivo.filename or "").lower().endswith(EXTENSIONS):
        raise HTTPException(415, "Solo se aceptan archivos .xlsx / .xlsm")
    data = await archivo.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Archivo demasiado grande (máx. 10 MB)")
    return data


@router.post("/preview")
async def preview(
    archivo: UploadFile = File(...),
    user: User = Depends(current_user),
    today: date = Depends(plant_today_dep),
) -> dict:
    """Analiza un Excel de cronograma y devuelve lo que se importaría. No crea planes ni acciones."""
    service.ensure_can_import(user)
    data = await read_upload(archivo)
    return service.preview(user, data=data, file_name=archivo.filename or "", today=today).to_dict()

import logging
from datetime import date

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import deployment_warnings, get_settings
from app.deps import plant_today_dep
from app.importers.excel_plan import ColumnProfile, ImportError_, parse_workbook
from app.routers import actions, auth, departments, indicators, invitations, plans, users
from app.services.errors import Conflict, Forbidden, Invalid, NotFound, ServiceError
from app.services.invitations import InvalidInvitation
from app.validation_errors import traducir

MAX_UPLOAD = 10 * 1024 * 1024

logger = logging.getLogger("app")


def log_deployment_warnings() -> None:
    for warning in deployment_warnings(get_settings()):
        logger.warning(warning)


get_settings()  # valida la configuración al arrancar (SECRET_KEY siempre; ENV=production exige DATABASE_URL)
log_deployment_warnings()

app = FastAPI(title="Plataforma de Planes de Acción", version="0.1.0")
app.include_router(auth.router)
app.include_router(departments.router)
app.include_router(users.router)
app.include_router(invitations.router)
app.include_router(plans.router)
app.include_router(actions.router)
app.include_router(indicators.router)

# Errores de los servicios -> HTTP. 409 incluye `acciones` / `planes` cuando hay algo que impide el cambio.
ERROR_STATUS = {Forbidden: 403, NotFound: 404, Conflict: 409, Invalid: 422, InvalidInvitation: 400}


@app.exception_handler(ServiceError)
def service_error(_: Request, exc: ServiceError) -> JSONResponse:
    content: dict = {"detail": exc.mensaje}
    if isinstance(exc, Conflict):
        if exc.acciones:
            content["acciones"] = exc.acciones
        if exc.planes:
            content["planes"] = exc.planes
    return JSONResponse(content, status_code=ERROR_STATUS.get(type(exc), 400))


# Validación de la petición -> 422 en español, sin devolver nunca el valor recibido (app/validation_errors.py).
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"mensaje": "Datos no válidos", "errores": traducir(exc.errors())}, status_code=422)


app.add_exception_handler(RequestValidationError, validation_error)


@app.get("/api/v1/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/v1/imports/preview")
async def import_preview(
    file: UploadFile = File(...),
    as_of: date | None = Query(None, description="Fecha de corte (por defecto hoy)"),
    profile: ColumnProfile | None = Query(None, description="Forzar perfil de columnas"),
    today: date = Depends(plant_today_dep),
) -> dict:
    """Analiza un Excel de cronograma y devuelve lo que se importaría. No escribe en BD."""
    if not (file.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(415, "Solo se aceptan archivos .xlsx / .xlsm")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Archivo demasiado grande (máx. 10 MB)")
    try:
        prev = parse_workbook(data, file.filename, as_of=as_of or today, profile=profile)
    except ImportError_ as e:
        raise HTTPException(422, str(e)) from e
    return prev.to_dict()

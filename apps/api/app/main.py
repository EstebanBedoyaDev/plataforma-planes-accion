import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import deployment_warnings, get_settings
from app.routers import actions, auth, departments, imports, indicators, invitations, plans, users
from app.services.errors import (
    Conflict,
    Forbidden,
    Invalid,
    NotFound,
    ServiceError,
    StorageUnavailable,
    TooLarge,
    UnsupportedType,
)
from app.services.invitations import InvalidInvitation
from app.validation_errors import traducir

logger = logging.getLogger("app")


def log_deployment_warnings() -> None:
    for warning in deployment_warnings(get_settings()):
        logger.warning(warning)


get_settings()  # valida la configuración al arrancar (SECRET_KEY siempre; ENV=production exige DATABASE_URL)
log_deployment_warnings()

app = FastAPI(title="Plataforma de Planes de Acción", version="0.1.0")


@app.middleware("http")
async def limit_import_uploads(request: Request, call_next):
    """Subidas al importador: se rechazan por `Content-Length` antes de recibir el cuerpo (FastAPI procesa el
    multipart antes de comprobar la sesión). El proxy del despliegue debe fijar además su propio tope."""
    if request.method == "POST" and request.url.path.startswith(imports.router.prefix):
        length = request.headers.get("content-length")
        if length is None or not length.isdigit():
            return JSONResponse({"detail": "Falta el tamaño de la petición (Content-Length)"}, status_code=411)
        if int(length) > imports.MAX_REQUEST:
            return JSONResponse({"detail": imports.TOO_LARGE}, status_code=413)
    return await call_next(request)


app.include_router(auth.router)
app.include_router(departments.router)
app.include_router(users.router)
app.include_router(invitations.router)
app.include_router(plans.router)
app.include_router(actions.router)
app.include_router(indicators.router)
app.include_router(imports.router)

# Errores de los servicios -> HTTP. 409 incluye `acciones` / `planes` cuando hay algo que impide el cambio.
ERROR_STATUS = {
    Forbidden: 403,
    NotFound: 404,
    Conflict: 409,
    TooLarge: 413,
    UnsupportedType: 415,
    Invalid: 422,
    StorageUnavailable: 503,
    InvalidInvitation: 400,
}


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

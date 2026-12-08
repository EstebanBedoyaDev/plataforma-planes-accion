import logging
import re

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import deployment_warnings, get_settings
from app.routers import (
    actions,
    auth,
    calendar,
    contractors,
    dashboards,
    departments,
    evidences,
    imports,
    indicators,
    invitations,
    mail_health,
    notifications,
    plans,
    users,
)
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
from app.storage import too_large_message
from app.validation_errors import traducir

logger = logging.getLogger("app")


def log_deployment_warnings() -> None:
    for warning in deployment_warnings(get_settings()):
        logger.warning(warning)


get_settings()  # valida la configuración al arrancar (SECRET_KEY siempre; ENV=production exige DATABASE_URL)
log_deployment_warnings()

# En producción no se publica la documentación interactiva (/docs, /redoc, /openapi.json): describe toda la API.
_DOCS = {} if get_settings().env != "production" else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Plataforma de Planes de Acción", version="0.1.0", **_DOCS)


# Tope del cuerpo de toda petición, por `Content-Length` y antes de recibirlo (FastAPI procesa el multipart antes de
# comprobar la sesión). El proxy del despliegue debe fijar además su propio tope (fase 8).
MAX_BODY = 1024 * 1024
MULTIPART_EXTRA = 512 * 1024  # el resto del formulario multipart
EVIDENCE_UPLOAD = re.compile(r"^/api/v1/actions/\d+/evidencias/?$")
# Contratistas (reglas-negocio §11): contrato en PDF (tope de las evidencias) e importador (tope del de planes).
CONTRACT_UPLOAD = re.compile(r"^/api/v1/contratistas/\d+/contratos/?$")
REQUIREMENT_UPLOAD = re.compile(r"^/api/v1/contratistas/\d+/requisitos/[a-z_.]+/archivos/?$")
CONTRACTOR_IMPORT = "/api/v1/contratistas/importar/"
BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _body_limit(method: str, path: str) -> tuple[int, str, bool]:
    """(tope, mensaje 413, ¿exige Content-Length?) de la petición. Las subidas siempre lo exigen."""
    if method == "POST" and path.startswith(imports.router.prefix):
        return imports.MAX_REQUEST, imports.TOO_LARGE, True
    if method == "POST" and path.startswith(CONTRACTOR_IMPORT):
        return imports.MAX_REQUEST, imports.TOO_LARGE, True
    if method == "POST" and (
        EVIDENCE_UPLOAD.match(path) or CONTRACT_UPLOAD.match(path) or REQUIREMENT_UPLOAD.match(path)
    ):
        max_bytes = get_settings().evidence_max_bytes
        return max_bytes + MULTIPART_EXTRA, too_large_message(max_bytes), True
    return MAX_BODY, "La petición es demasiado grande", False


@app.middleware("http")
async def limit_request_body(request: Request, call_next):
    """Sin `Content-Length`: 411 si el cuerpo va por trozos (Transfer-Encoding) o si es una subida de archivos; una
    petición sin ninguna de las dos cabeceras no tiene cuerpo. Con él: 413 si supera el tope de su ruta."""
    if request.method in BODY_METHODS:
        max_bytes, too_large, required = _body_limit(request.method, request.url.path)
        length = request.headers.get("content-length")
        if length is None:
            if required or "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "Falta el tamaño de la petición (Content-Length)"}, status_code=411)
        elif not length.isdigit():
            return JSONResponse({"detail": "Falta el tamaño de la petición (Content-Length)"}, status_code=411)
        elif int(length) > max_bytes:
            return JSONResponse({"detail": too_large}, status_code=413)
    return await call_next(request)


app.include_router(auth.router)
app.include_router(departments.router)
app.include_router(users.router)
app.include_router(invitations.router)
app.include_router(plans.router)
app.include_router(actions.router)
app.include_router(indicators.router)
app.include_router(imports.router)
app.include_router(evidences.router)
app.include_router(calendar.router)
app.include_router(notifications.router)
app.include_router(dashboards.router)
app.include_router(contractors.router)
app.include_router(mail_health.router)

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

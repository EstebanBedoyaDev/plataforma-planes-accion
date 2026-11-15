"""Errores de los servicios; `app.main` los traduce a HTTP (403, 404, 409, 413, 415, 422, 503). Mensajes en español."""

FORBIDDEN = "No tienes permiso para realizar esta acción"


class ServiceError(Exception):
    def __init__(self, mensaje: str) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje


class Forbidden(ServiceError):
    def __init__(self, mensaje: str = FORBIDDEN) -> None:
        super().__init__(mensaje)


class NotFound(ServiceError):
    pass


class Invalid(ServiceError):
    pass


class Conflict(ServiceError):
    """Choca con el estado actual. `acciones` y `planes` listan lo que lo impide (p. ej. acciones abiertas)."""

    def __init__(self, mensaje: str, acciones: list[dict] | None = None, planes: list[dict] | None = None) -> None:
        super().__init__(mensaje)
        self.acciones = acciones or []
        self.planes = planes or []


class TooLarge(ServiceError):
    """El archivo supera el tope (413)."""


class UnsupportedType(ServiceError):
    """Tipo de archivo no permitido, decidido por el contenido (415)."""


class StorageUnavailable(ServiceError):
    """No se pudo escribir en el almacenamiento (disco lleno, permisos): 503, sin detalles internos."""

    def __init__(self, mensaje: str = "No se pudo guardar el archivo; inténtalo más tarde") -> None:
        super().__init__(mensaje)

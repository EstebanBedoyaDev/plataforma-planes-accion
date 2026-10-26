"""Errores de los servicios; `app.main` los traduce a HTTP (403, 404, 409, 422). Mensajes en español."""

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
    """Choca con el estado actual. `acciones` lista las que lo impiden (p. ej. acciones abiertas)."""

    def __init__(self, mensaje: str, acciones: list[dict] | None = None) -> None:
        super().__init__(mensaje)
        self.acciones = acciones or []

"""Traducción al español de los errores de validación de FastAPI/Pydantic (respuestas 422).

Cada error se construye solo con `type`, `loc` y `ctx`: nunca con `input` ni `msg`, que pueden contener el valor
recibido (p. ej. una contraseña). Ojo: `loc` también puede traer texto del cliente (claves de un `dict[str, X]`,
campos sobrantes con `extra="forbid"`); en `extra_forbidden` no se devuelve el campo, y los cuerpos de petición no
deben usar `dict[str, X]` con claves libres.
"""

from typing import Any

GENERICO = "Valor no válido"
FECHA = "Debe ser una fecha válida (AAAA-MM-DD)"
# Sin `campo`: en json_invalid, loc es una posición del texto; en extra_forbidden, el nombre lo puso el cliente.
SIN_CAMPO = {"json_invalid", "extra_forbidden"}
ORIGENES = {"body", "query", "path", "header", "cookie"}


class ReglaInvalida(ValueError):
    """Error de nuestros validadores. Su texto se muestra tal cual: escribirlo en español y NUNCA incluir el valor."""


def _campo(loc: tuple | list) -> str | None:
    partes = list(loc)
    if partes and partes[0] in ORIGENES:
        partes = partes[1:]
    return ".".join(str(p) for p in partes) or None


def _detalle(tipo: str, ctx: dict[str, Any]) -> str:
    match tipo:
        case "missing":
            return "Este campo es obligatorio"
        case "string_too_short":
            minimo = ctx.get("min_length")
            if minimo == 1:
                return "Este campo no puede estar vacío"
            return f"Debe tener al menos {minimo} caracteres"
        case "string_too_long":
            return f"Debe tener como máximo {ctx.get('max_length')} caracteres"
        case "enum" | "literal_error":
            opciones = str(ctx.get("expected", "")).replace(" or ", " o ")
            return f"Valor no permitido. Opciones: {opciones}" if opciones else "Valor no permitido"
        case "int_parsing":
            return "Debe ser un número entero"
        case "value_error":
            error = ctx.get("error")
            return str(error) if isinstance(error, ReglaInvalida) else GENERICO
        case "json_invalid":
            return "El cuerpo de la petición no es un JSON válido"
        case "date_parsing" | "date_type" | "date_from_datetime_parsing" | "date_from_datetime_inexact":
            return FECHA
        case "bool_parsing":
            return "Debe ser verdadero o falso"
        case "string_type":
            return "Debe ser texto"
        case "list_type":
            return "Debe ser una lista"
        case "extra_forbidden":
            return "Campo no permitido"
        case "greater_than":
            return f"Debe ser mayor que {ctx.get('gt')}"
        case "less_than":
            return f"Debe ser menor que {ctx.get('lt')}"
        case "greater_than_equal":
            return f"Debe ser mayor o igual que {ctx.get('ge')}"
        case "less_than_equal":
            return f"Debe ser menor o igual que {ctx.get('le')}"
    return GENERICO


def traducir(errors: list[dict[str, Any]]) -> list[dict[str, str | None]]:
    errores = []
    for e in errors:
        tipo = e.get("type", "")
        campo = None if tipo in SIN_CAMPO else _campo(e.get("loc", ()))
        errores.append({"campo": campo, "detalle": _detalle(tipo, e.get("ctx") or {})})
    return errores

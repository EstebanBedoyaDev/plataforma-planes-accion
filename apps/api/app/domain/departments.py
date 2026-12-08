"""Tipo de departamento (decisión del cliente, 2026-11-29; reglas-negocio §4.1): define en qué tablero salen sus planes,
"Indicadores – Áreas" o "Indicadores – Infraestructura". Lo cambia el admin; nunca se deduce de nombres ni códigos.

`contratistas` (2026-12-08, §11.10): el departamento de los compromisos de contratistas. Lo crea y lo maneja el sistema
(el admin no pone ni quita ese tipo); sus planes no cuentan en los indicadores ni en el inicio, y gerencia no lo ve."""

from enum import StrEnum


class DepartmentKind(StrEnum):
    AREAS = "areas"
    INFRAESTRUCTURA = "infraestructura"
    CONTRATISTAS = "contratistas"


# Tipos que cuentan en indicadores, tableros de alcance, inicio y resúmenes semanales; los que el admin elige.
INDICATOR_KINDS = frozenset({DepartmentKind.AREAS, DepartmentKind.INFRAESTRUCTURA})

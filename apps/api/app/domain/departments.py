"""Tipo de departamento (decisión del cliente, 2026-11-29; reglas-negocio §4.1): define en qué tablero salen sus planes,
"Indicadores – Áreas" o "Indicadores – Infraestructura". Lo cambia el admin; nunca se deduce de nombres ni códigos."""

from enum import StrEnum


class DepartmentKind(StrEnum):
    AREAS = "areas"
    INFRAESTRUCTURA = "infraestructura"

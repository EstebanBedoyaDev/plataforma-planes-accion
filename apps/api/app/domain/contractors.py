"""Contratistas (docs/reglas-negocio.md §11, fase 10; decisiones del cliente 2026-12-05 y 2026-12-07). Puro, sin BD.

- Categorías fijas: un contratista puede tener varias y responde un solo cuestionario.
- Temas de revisión: cada sección del formato CUM-FOR-RSPO-01 tiene uno (Legal: secciones 1 y 6; Laboral: 2; SSO: 3;
  Ambiental: 4; Trazabilidad de palma: 5).
- Ficha: textos sin espacios sobrantes (vacío = sin dato) y con su largo máximo; la empresa es obligatoria. El alcance
  y la clasificación de riesgo (la define Agroaceite) son listas cerradas. Nada se borra: se desactiva.
"""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum
from typing import Any


class Category(StrEnum):
    TRANSPORTE_FRUTA = "transporte_fruta"
    TRANSPORTE_ACEITE = "transporte_aceite"
    TRANSPORTE_PERSONAL = "transporte_personal"
    MAQUINARIA = "maquinaria"
    COMEDORES = "comedores"
    SEGURIDAD = "seguridad"
    RIEGO = "riego"


CATEGORY_LABEL = {
    Category.TRANSPORTE_FRUTA: "Transporte de Fruta",
    Category.TRANSPORTE_ACEITE: "Transporte de Aceite",
    Category.TRANSPORTE_PERSONAL: "Transporte de Personal",
    Category.MAQUINARIA: "Maquinaria",
    Category.COMEDORES: "Comedores",
    Category.SEGURIDAD: "Seguridad",
    Category.RIEGO: "Riego",
}


class Topic(StrEnum):
    LEGAL = "legal"
    LABORAL = "laboral"
    SSO = "sso"
    AMBIENTAL = "ambiental"
    TRAZABILIDAD = "trazabilidad"


TOPIC_LABEL = {
    Topic.LEGAL: "Legal",
    Topic.LABORAL: "Laboral",
    Topic.SSO: "SSO",
    Topic.AMBIENTAL: "Ambiental",
    Topic.TRAZABILIDAD: "Trazabilidad de palma",
}


class Scope(StrEnum):
    """Alcance de la actividad (sección 0 del formato). Decide si aplica la sección 5 (trazabilidad)."""

    CULTIVO_EXTRACTORA = "cultivo_extractora"
    CADENA_SUMINISTRO = "cadena_suministro"
    SERVICIO_GENERAL = "servicio_general"


# Las 7 categorías son servicios: el importador deja este alcance por defecto (ajuste del cliente, 2026-12-07).
DEFAULT_IMPORT_SCOPE = Scope.SERVICIO_GENERAL


class RiskLevel(StrEnum):
    """Clasificación interna de riesgo: la define Agroaceite."""

    MEDIO = "medio"
    ALTO = "alto"
    CRITICO = "critico"


# Cuestionario con el que nace todo contratista nuevo (la plantilla vive en contractor_questionnaire.py).
TEMPLATE_CODE = "CUM-FOR-RSPO-01"
TEMPLATE_VERSION = "4.0"

MAX_WORKERS = 100_000
NOTE_MAX_LEN = 500

# Campo de la ficha -> largo máximo (texto libre; el modelo usa los mismos largos).
TEXT_FIELDS: dict[str, int] = {
    "name": 160,
    "contact_name": 160,
    "phone": 60,
    "email": 190,
    "farm": 100,
    "user_area": 100,
    "service": 160,
    "legal_name": 200,
    "tax_id": 30,
    "legal_representative": 160,
    "subcontractors": 500,
}
INT_FIELDS = ("workers_assigned", "workers_total")
FIELD_LABEL = {
    "name": "La empresa o nombre comercial",
    "contact_name": "El contacto",
    "phone": "El teléfono",
    "email": "El correo",
    "farm": "La finca",
    "user_area": "El área usuaria",
    "service": "El servicio",
    "legal_name": "La razón social",
    "tax_id": "El NIT",
    "legal_representative": "El representante legal",
    "subcontractors": "Los subcontratistas",
}


class ContractorRuleError(ValueError):
    """Dato de la ficha que no cumple las reglas (mensaje en español, sin el valor recibido)."""


def normalize_key(s: Any) -> str:
    """Clave para comparar nombres de empresa (sin tildes, mayúsculas ni espacios sobrantes)."""
    s = "" if s is None else str(s)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def clean_text(value: Any, field: str) -> str | None:
    """Texto sin espacios sobrantes; vacío = sin dato. Más largo que el máximo: error (no se corta)."""
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text:
        return None
    limit = TEXT_FIELDS[field]
    if len(text) > limit:
        raise ContractorRuleError(f"{FIELD_LABEL[field]} admite como máximo {limit} caracteres")
    return text


def clean_workers(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_WORKERS:
        raise ContractorRuleError(f"El número de trabajadores debe estar entre 0 y {MAX_WORKERS}")
    return value


def clean_categories(values: Any) -> list[Category]:
    """Al menos una categoría, sin repetir; en el orden de declaración."""
    try:
        cats = {Category(v) for v in values or ()}
    except ValueError as e:
        raise ContractorRuleError("Categoría desconocida") from e
    if not cats:
        raise ContractorRuleError("Elige al menos una categoría")
    return [c for c in Category if c in cats]


def category_from_label(text: Any) -> Category | None:
    """Categoría por su nombre visible (como viene en el Excel), sin tildes ni mayúsculas."""
    key = normalize_key(text)
    for cat, label in CATEGORY_LABEL.items():
        if key in (normalize_key(label), cat.value.replace("_", " ")):
            return cat
    return None

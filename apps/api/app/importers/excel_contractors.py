"""Importador de la lista de contratistas (reglas-negocio §11). NUNCA escribe en BD: produce una vista previa que una
persona confirma (regla 5; el servicio es app/services/contractor_imports.py).

Formatos aceptados, ambos por encabezados (sin tildes ni mayúsculas) en una misma fila, en cualquier orden:
- la hoja «Contratistas» de la lista consolidada que preparó el cliente, y
- la plantilla oficial (`plantilla_contratistas.xlsx`, `make template`), con esas mismas columnas.
Obligatorias: Categoría y Empresa / nombre comercial. Opcionales: También en, Servicio, Contacto, Teléfono, Correo,
Finca y Área usuaria. Las columnas de validación (Origen del dato, Qué cambió, Revisar, ¿Datos correctos?, Corrección)
no se importan: si una fila trae «No» o una corrección, la vista previa lo advierte (sin repetir el valor).

Lectura acotada con las mismas defensas que el importador de planes (bomba zip, defusedxml, streaming, tope de
filas). Las advertencias y los motivos nunca repiten el valor de una celda (pueden traer datos personales).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.domain import contractors as dom
from app.domain.contractors import Category, ContractorRuleError
from app.importers.excel_plan import (
    HEADER_SEARCH_ROWS,
    ImportError_,
    _blank,
    _check_zip,
    _norm,
    _open_workbook,
    _read_rows,
)

TEMPLATE_PATH = Path(__file__).resolve().parent / "plantilla_contratistas.xlsx"
MAX_ROWS = 2000
SHEET_NAME = "contratistas"

# Campo -> encabezados aceptados (normalizados).
COLUMNS: dict[str, tuple[str, ...]] = {
    "category": ("categoria",),
    "name": ("empresa / nombre comercial", "empresa", "nombre comercial"),
    "also_in": ("tambien en",),
    "service": ("servicio",),
    "contact_name": ("contacto (propietario o representante)", "contacto"),
    "phone": ("telefono",),
    "email": ("correo",),
    "farm": ("finca",),
    "user_area": ("area usuaria en agroaceite", "area usuaria"),
    "data_ok": ("datos correctos? (si / no)", "datos correctos?", "datos correctos"),
    "correction": ("correccion (si aplica)", "correccion"),
}
REQUIRED = ("category", "name")
TEXT_COLUMNS = ("service", "contact_name", "phone", "email", "farm", "user_area")
# Encabezados de la plantilla oficial, en orden (app/cli/build_template.py).
TEMPLATE_HEADERS = (
    "N.º",
    "Categoría",
    "También en",
    "Servicio",
    "Empresa / nombre comercial",
    "Contacto (propietario o representante)",
    "Teléfono",
    "Correo",
    "Finca",
    "Área usuaria en Agroaceite",
)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FIELD_NAME = {
    "service": "Servicio",
    "contact_name": "Contacto",
    "phone": "Teléfono",
    "email": "Correo",
    "farm": "Finca",
    "user_area": "Área usuaria",
}


@dataclass
class ContractorDraft:
    row: int
    name: str
    name_key: str
    categories: list[Category]
    fields: dict[str, str | None]  # contacto, teléfono, correo, finca, área usuaria, servicio


@dataclass
class SkippedRow:
    row: int
    reason: str


@dataclass
class ContractorPreview:
    file_name: str
    sha256: str
    sheet: str
    drafts: list[ContractorDraft]
    warnings: list[str] = field(default_factory=list)
    skipped: list[SkippedRow] = field(default_factory=list)


def _clean(v: Any) -> str | None:
    if v is None:
        return None
    text = re.sub(r"\s+", " ", str(v)).strip()
    return text or None


def _header_map(row: tuple[Any, ...]) -> dict[str, int] | None:
    normed = [_norm(v).lstrip("¿") for v in row]
    found: dict[str, int] = {}
    for col, header in enumerate(normed):
        for name, aliases in COLUMNS.items():
            if header in aliases and name not in found:
                found[name] = col
    return found if all(r in found for r in REQUIRED) else None


def _find_header(rows: list[tuple[Any, ...]]) -> tuple[int, dict[str, int]] | None:
    for i, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
        if (m := _header_map(row)) is not None:
            return i, m
    return None


def _load(data: bytes) -> tuple[str, list[tuple[Any, ...]], int, dict[str, int]]:
    _check_zip(data)
    wb = _open_workbook(data, data_only=True)
    try:
        names = sorted(wb.sheetnames, key=lambda n: _norm(n) != SHEET_NAME)  # «Contratistas» primero
        for name in names:
            found = _find_header(_read_rows(wb[name], limit=HEADER_SEARCH_ROWS))
            if found:
                return name, _read_rows(wb[name]), *found
    except ImportError_:
        raise
    except Exception as e:
        raise ImportError_("No se pudo leer el archivo: no es un Excel .xlsx válido.") from e
    finally:
        wb.close()
    raise ImportError_(
        "No se encontró la fila de encabezados: el archivo debe traer al menos las columnas «Categoría» y «Empresa / "
        "nombre comercial» (usa la plantilla de contratistas)."
    )


def _cell(row: tuple[Any, ...], cols: dict[str, int], name: str) -> Any:
    col = cols.get(name)
    return row[col] if col is not None and col < len(row) else None


def _other_categories(raw: Any) -> tuple[list[Category], bool]:
    """«También en»: una o varias categorías separadas por coma, punto y coma o barra. (categorías, ¿alguna rara?)."""
    text = _clean(raw)
    if not text:
        return [], False
    found, unknown = [], False
    for part in re.split(r"[,;/]", text):
        if not part.strip():
            continue
        cat = dom.category_from_label(part)
        if cat is None:
            unknown = True
        else:
            found.append(cat)
    return found, unknown


def _row_fields(r: int, row: tuple[Any, ...], cols: dict[str, int], warnings: list[str]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for name in TEXT_COLUMNS:
        try:
            value = dom.clean_text(_cell(row, cols, name), name)
        except ContractorRuleError:
            warnings.append(f"Fila {r}: «{FIELD_NAME[name]}» es demasiado largo; se importa sin ese dato.")
            value = None
        if name == "email" and value is not None:
            value = value.lower()
            if not EMAIL_RE.match(value):
                warnings.append(f"Fila {r}: el correo no es válido; se importa sin correo.")
                value = None
        out[name] = value
    return out


def parse_workbook(data: bytes, file_name: str) -> ContractorPreview:
    sheet, rows, header_idx, cols = _load(data)
    drafts: list[ContractorDraft] = []
    warnings: list[str] = []
    skipped: list[SkippedRow] = []
    seen: dict[str, int] = {}
    for i in range(header_idx + 1, len(rows)):
        row, r = rows[i], i + 1  # nº de fila del Excel
        if _blank(row):
            continue
        name_raw = _clean(_cell(row, cols, "name"))
        if not name_raw:
            skipped.append(SkippedRow(r, "Sin empresa o nombre comercial"))
            continue
        try:
            name = dom.clean_text(name_raw, "name")
        except ContractorRuleError:
            skipped.append(SkippedRow(r, "La empresa o nombre comercial es demasiado larga"))
            continue
        assert name is not None
        category = dom.category_from_label(_cell(row, cols, "category"))
        if category is None:
            skipped.append(SkippedRow(r, "Categoría vacía o desconocida"))
            continue
        key = dom.normalize_key(name)
        if key in seen:
            skipped.append(SkippedRow(r, f"Empresa repetida en el archivo (ya está en la fila {seen[key]})"))
            continue
        seen[key] = r
        others, unknown = _other_categories(_cell(row, cols, "also_in"))
        if unknown:
            warnings.append(f"Fila {r}: «También en» trae una categoría desconocida; se omitió esa categoría.")
        cats = [c for c in Category if c == category or c in others]
        if _norm(_cell(row, cols, "data_ok")) == "no" or _clean(_cell(row, cols, "correction")):
            warnings.append(
                f"Fila {r}: está marcada para corregir («¿Datos correctos?» o «Corrección»); se importan los datos "
                "de la fila: corrígelos en la ficha."
            )
        drafts.append(ContractorDraft(r, name, key, cats, _row_fields(r, row, cols, warnings)))
        if len(drafts) > MAX_ROWS:
            raise ImportError_(f"El archivo tiene más de {MAX_ROWS} contratistas: divídelo en varios archivos.")
    if not drafts and not skipped:
        raise ImportError_("El archivo no tiene filas de contratistas debajo de los encabezados.")
    return ContractorPreview(
        file_name=file_name,
        sha256=hashlib.sha256(data).hexdigest(),
        sheet=sheet,
        drafts=drafts,
        warnings=warnings,
        skipped=skipped,
    )

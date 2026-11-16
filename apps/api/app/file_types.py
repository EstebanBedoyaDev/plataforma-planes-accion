"""Tipo de un archivo subido decidido por su CONTENIDO (docs/reglas-negocio.md §2.4). Puro, sin BD ni disco propio.

Nunca se mira la extensión ni el Content-Type del navegador. PDF, JPEG y PNG por su firma; Word y Excel (OOXML) por
su estructura: ZIP válido sin bomba, `[Content_Types].xml` (leído acotado y con defusedxml) cuya parte principal es
exactamente la de un documento o un libro, que existe en el ZIP. Contenido activo (macros `vbaProject.bin`/
`vbaData.xml`, objetos OLE incrustados `oleObject*`, ActiveX o documentos con macros incrustados) se rechaza en
evidencias con un mensaje que pide guardarlo como PDF; el importador lo acepta (`allow_active_content`).
Plantillas (.dotx/.xltx), .doc/.xls antiguos y Office con contraseña (contenedor OLE) no pasan.
`XLSM` existe solo para el archivo original del importador (que acepta .xlsm, §9).
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from enum import StrEnum
from typing import BinaryIO

from defusedxml import ElementTree

from app.ooxml import check_zip_bomb


class FileKind(StrEnum):
    PDF = "pdf"
    JPEG = "jpeg"
    PNG = "png"
    DOCX = "docx"
    XLSX = "xlsx"
    XLSM = "xlsm"


MIME = {
    FileKind.PDF: "application/pdf",
    FileKind.JPEG: "image/jpeg",
    FileKind.PNG: "image/png",
    FileKind.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileKind.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    FileKind.XLSM: "application/vnd.ms-excel.sheet.macroEnabled.12",
}
KIND_BY_MIME = {mime: kind for kind, mime in MIME.items()}
# Extensiones aceptadas en el nombre visible; la primera es la que se añade si falta.
EXTENSIONS = {
    FileKind.PDF: (".pdf",),
    FileKind.JPEG: (".jpg", ".jpeg"),
    FileKind.PNG: (".png",),
    FileKind.DOCX: (".docx",),
    FileKind.XLSX: (".xlsx",),
    FileKind.XLSM: (".xlsm",),
}
LABELS = {
    FileKind.PDF: "PDF",
    FileKind.JPEG: "JPG",
    FileKind.PNG: "PNG",
    FileKind.DOCX: "Word",
    FileKind.XLSX: "Excel",
    FileKind.XLSM: "Excel con macros",
}

EVIDENCE_KINDS = frozenset({FileKind.PDF, FileKind.JPEG, FileKind.PNG, FileKind.DOCX, FileKind.XLSX})
IMPORT_KINDS = frozenset({FileKind.XLSX, FileKind.XLSM})

UNSUPPORTED = {
    EVIDENCE_KINDS: (
        "Tipo de archivo no permitido: se aceptan PDF, JPG, PNG, Word (.docx) y Excel (.xlsx), sin macros ni contraseña"
    ),
    IMPORT_KINDS: "No se pudo abrir el archivo: no es un Excel .xlsx válido.",
}
ACTIVE_CONTENT = (
    "El documento tiene macros, objetos incrustados o controles ActiveX y no se acepta como evidencia: guárdalo como "
    "PDF y súbelo de nuevo"
)

_DOCX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_XLSX_MAIN = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
_XLSM_MAIN = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
_MAIN_TYPES = {_DOCX_MAIN: FileKind.DOCX, _XLSX_MAIN: FileKind.XLSX, _XLSM_MAIN: FileKind.XLSM}
# Macros VBA del propio documento (un .xlsx con ellas es en realidad un .xlsm).
_VBA_PARTS = ("vbaproject.bin", "vbadata.xml")
_VBA_TYPES = ("vbaproject",)
# Contenido activo, además de las macros: objetos OLE incrustados (un "Package" puede llevar un ejecutable), ActiveX
# y documentos con macros incrustados. NO lo es la hoja .xlsx de un gráfico (word/embeddings/*.xlsx) ni los
# controles de formulario comunes de Excel (xl/ctrlProps).
_ACTIVE_PART_PREFIXES = ("oleobject", "activex")
_ACTIVE_EMBED_EXTS = (".xlsm", ".docm", ".pptm", ".xltm", ".dotm", ".potm", ".ppsm", ".xlam", ".ppam", ".xlsb")
_ACTIVE_TYPES = ("macroenabled", "oleobject", "activex")
_CT_NS = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_MAX_CONTENT_TYPES = 1024 * 1024


class UnsupportedFile(ValueError):
    """El contenido no es de un tipo permitido. El mensaje no repite nada del archivo."""


def detect(f: BinaryIO, allowed: frozenset[FileKind], *, allow_active_content: bool = False) -> FileKind:
    """Tipo de `f` (seekable) entre `allowed`; deja `f` al inicio. Lanza `UnsupportedFile`.

    Contenido activo (macros, OLE incrustado, ActiveX) se rechaza salvo `allow_active_content`, que usa solo el
    importador: el Excel de un plan se acepta con él, como acepta .xlsm (§9). Las evidencias nunca (§2.4)."""
    message = UNSUPPORTED.get(allowed, UNSUPPORTED[EVIDENCE_KINDS])
    try:
        kind, active = _detect(f)
    except Exception as e:  # ZIP roto, bomba, XML malicioso (defusedxml)…: siempre rechazo, nunca 500
        raise UnsupportedFile(message) from e
    finally:
        f.seek(0)
    if kind is not None and active and not allow_active_content:
        raise UnsupportedFile(ACTIVE_CONTENT)
    if kind is None or kind not in allowed:
        raise UnsupportedFile(message)
    return kind


def _detect(f: BinaryIO) -> tuple[FileKind | None, bool]:
    """(tipo, ¿contenido activo?)."""
    f.seek(0)
    head = f.read(8)
    if head.startswith(b"%PDF-"):
        return FileKind.PDF, False
    if head.startswith(b"\xff\xd8\xff"):
        return FileKind.JPEG, False
    if head == b"\x89PNG\r\n\x1a\n":
        return FileKind.PNG, False
    if head.startswith(b"PK\x03\x04"):
        f.seek(0)
        return _ooxml(f)
    return None, False


def _ooxml(f: BinaryIO) -> tuple[FileKind | None, bool]:
    with zipfile.ZipFile(f) as zf:
        check_zip_bomb(zf)
        names = {n.lstrip("/") for n in zf.namelist()}
        with zf.open("[Content_Types].xml") as ct:
            raw = ct.read(_MAX_CONTENT_TYPES + 1)
    if len(raw) > _MAX_CONTENT_TYPES:
        return None, False
    bases = [n.lower().rsplit("/", 1)[-1] for n in names]
    root = ElementTree.fromstring(raw)
    elements = [el for el in root if el.tag in (f"{_CT_NS}Default", f"{_CT_NS}Override")]
    other_types = [el.get("ContentType", "").lower() for el in elements if el.get("ContentType") not in _MAIN_TYPES]
    has_vba = any(b in _VBA_PARTS for b in bases) or any(m in t for t in other_types for m in _VBA_TYPES)
    active = (
        has_vba
        or any(b.startswith(_ACTIVE_PART_PREFIXES) or b.endswith(_ACTIVE_EMBED_EXTS) for b in bases)
        or any(m in t for t in other_types for m in _ACTIVE_TYPES)
    )
    mains = {
        _MAIN_TYPES[el.get("ContentType", "")]: (el.get("PartName") or "").lstrip("/")
        for el in root
        if el.tag == f"{_CT_NS}Override" and el.get("ContentType", "") in _MAIN_TYPES
    }
    if len(mains) != 1:
        return None, False  # ninguna parte principal conocida (plantilla, otro formato) o ambiguo
    ((kind, part),) = mains.items()
    if part not in names:
        return None, False
    if kind == FileKind.DOCX:
        return FileKind.DOCX, active
    if kind == FileKind.XLSM or has_vba:
        return FileKind.XLSM, True
    return FileKind.XLSX, active


# ---------- nombre visible ----------

MAX_NAME = 255
_SPACES = re.compile(r"\s+")


def safe_display_name(raw: str | None, kind: FileKind) -> str:
    """Nombre para mostrar a quien puede descargar y para el Content-Disposition: sin ruta, sin caracteres de control
    ni de formato (incluye los bidi), espacios colapsados, con la extensión del tipo real y como mucho 255 caracteres.
    Nunca se usa para armar una ruta en disco."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch) not in ("Cc", "Cf", "Cs", "Co", "Cn"))
    name = _SPACES.sub(" ", name).strip()
    if name in ("", ".", ".."):
        name = "archivo"
    exts = EXTENSIONS[kind]
    ext = "" if name.lower().endswith(exts) else exts[0]
    if not ext:  # conserva la extensión que trae (p. ej. .jpeg o .JPG)
        ext = name[name.rfind(".") :]
        name = name[: name.rfind(".")]
    return name[: MAX_NAME - len(ext)] + ext

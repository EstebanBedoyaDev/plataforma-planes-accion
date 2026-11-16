"""Tipo de archivo por contenido y nombre visible saneado (docs/reglas-negocio.md §2.4). Puro, sin disco."""

from io import BytesIO

import pytest

from app.file_types import (
    EVIDENCE_KINDS,
    IMPORT_KINDS,
    FileKind,
    UnsupportedFile,
    detect,
    safe_display_name,
)
from app.importers.excel_plan import TEMPLATE_PATH
from tests import file_builders as fb

VALID = {
    FileKind.PDF: fb.pdf,
    FileKind.PNG: fb.png,
    FileKind.JPEG: fb.jpeg,
    FileKind.DOCX: fb.docx,
    FileKind.XLSX: fb.xlsx,
}


def _detect(data: bytes, allowed=EVIDENCE_KINDS) -> FileKind:
    return detect(BytesIO(data), allowed)


@pytest.mark.parametrize("kind", list(VALID))
def test_detects_each_allowed_evidence_type_by_content(kind):
    assert _detect(VALID[kind]()) == kind


def test_detection_leaves_the_stream_at_the_start():
    f = BytesIO(fb.pdf())
    detect(f, EVIDENCE_KINDS)
    assert f.tell() == 0


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(fb.HTML, id="html-con-extension-pdf"),
        pytest.param(fb.SVG, id="svg"),
        pytest.param(fb.EXE, id="ejecutable"),
        pytest.param(fb.OLE_DOC, id="doc-xls-antiguo-u-office-con-clave"),
        pytest.param(fb.plain_zip(), id="zip"),
        pytest.param(fb.docx(vba=True), id="docx-con-vbaProject"),
        pytest.param(fb.docx(main=fb.DOCM_MAIN), id="docm"),
        pytest.param(fb.docx(main=fb.DOTX_MAIN), id="plantilla-dotx"),
        pytest.param(fb.docx(with_part=False), id="docx-sin-documento"),
        pytest.param(
            fb.docx(extra_types='<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/>'),
            id="docx-que-declara-vba",
        ),
        pytest.param(
            fb.docx(
                extra_types='<Default Extension="bin" '
                'ContentType="application/vnd.openxmlformats-officedocument.oleObject"/>'
            ),
            id="docx-con-objeto-ole",
        ),
        pytest.param(fb.docx(extra_part="word/embeddings/oleObject1.bin"), id="docx-con-oleObject-bin"),
        pytest.param(fb.docx(extra_part="word/activeX/activeX1.bin"), id="docx-con-activex"),
        pytest.param(fb.xlsm(), id="xlsm"),
        pytest.param(fb.xlsx_with_vba(), id="xlsx-con-vbaProject"),
        pytest.param(b"PK\x03\x04roto", id="zip-roto"),
        pytest.param(b"%PD", id="truncado"),
        pytest.param(b"", id="vacio"),
    ],
)
def test_rejects_anything_else_for_evidences(data):
    with pytest.raises(UnsupportedFile):
        _detect(data)


def test_rejects_zip_bomb():
    with pytest.raises(UnsupportedFile):
        _detect(fb.zip_bomb())


def test_import_original_accepts_xlsx_and_xlsm_only():
    assert _detect(fb.xlsx(), IMPORT_KINDS) == FileKind.XLSX
    assert _detect(fb.xlsm(), IMPORT_KINDS) == FileKind.XLSM
    assert _detect(fb.xlsx_with_vba(), IMPORT_KINDS) == FileKind.XLSM
    for data in (fb.pdf(), fb.docx(), fb.docx(vba=True)):
        with pytest.raises(UnsupportedFile):
            _detect(data, IMPORT_KINDS)


def test_official_template_passes_the_import_detector():
    assert _detect(TEMPLATE_PATH.read_bytes(), IMPORT_KINDS) == FileKind.XLSX


def test_error_message_is_spanish_and_does_not_echo_the_content():
    with pytest.raises(UnsupportedFile) as e:
        _detect(fb.HTML)
    assert "Tipo de archivo no permitido" in str(e.value)
    assert "script" not in str(e.value)


# ---------- nombre visible ----------


@pytest.mark.parametrize(
    ("raw", "kind", "expected"),
    [
        ("informe.pdf", FileKind.PDF, "informe.pdf"),
        ("../../etc/passwd.pdf", FileKind.PDF, "passwd.pdf"),
        ("C:\\Users\\x\\Documentos\\acta.docx", FileKind.DOCX, "acta.docx"),
        ("fo\x00to\x1b[31m.jpg", FileKind.JPEG, "foto[31m.jpg"),
        ("nombre\u202egpj.pdf", FileKind.PDF, "nombregpj.pdf"),  # bidi override (RLO)
        ("  acta  final .pdf ", FileKind.PDF, "acta final .pdf"),
        ("foto.jpeg", FileKind.JPEG, "foto.jpeg"),
        ("FOTO.JPG", FileKind.JPEG, "FOTO.JPG"),
        ("informe.pdf", FileKind.PNG, "informe.pdf.png"),  # extensión del tipo real
        ("sin_extension", FileKind.XLSX, "sin_extension.xlsx"),
        ("", FileKind.PDF, "archivo.pdf"),
        ("../", FileKind.PDF, "archivo.pdf"),
        (None, FileKind.PNG, "archivo.png"),
    ],
)
def test_safe_display_name(raw, kind, expected):
    assert safe_display_name(raw, kind) == expected


def test_safe_display_name_is_cut_to_255_keeping_the_extension():
    name = safe_display_name("a" * 400 + ".pdf", FileKind.PDF)
    assert len(name) == 255
    assert name.endswith("a.pdf")

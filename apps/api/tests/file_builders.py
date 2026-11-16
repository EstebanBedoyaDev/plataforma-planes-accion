"""Archivos ficticios generados en código para probar la detección de tipos (nunca archivos reales del cliente)."""

import zipfile
from io import BytesIO

import openpyxl

from app.cli import fake_files

DOCX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
DOCM_MAIN = "application/vnd.ms-word.document.macroEnabled.main+xml"
DOTX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"
XLSM_MAIN = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"

RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    'officeDocument" Target="word/document.xml"/></Relationships>'
)


def pdf() -> bytes:
    return fake_files.pdf()


def png() -> bytes:
    return fake_files.png()


def jpeg() -> bytes:
    """Cabecera JFIF + relleno: basta para la firma (no se decodifica la imagen)."""
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + b"\x00" * 64 + b"\xff\xd9"


def docx(
    *, main: str = DOCX_MAIN, vba: bool = False, extra_types: str = "", with_part: bool = True, extra_part: str = ""
) -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{main}"/>{extra_types}</Types>',
        )
        z.writestr("_rels/.rels", RELS)
        if with_part:
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>Evidencia ficticia</w:t></w:r></w:p></w:body></w:document>",
            )
        if vba:
            z.writestr("word/vbaProject.bin", b"\xd0\xcf\x11\xe0fake")
        if extra_part:
            z.writestr(extra_part, b"\xd0\xcf\x11\xe0fake")
    return out.getvalue()


def xlsx() -> bytes:
    wb = openpyxl.Workbook()
    wb.active["A1"] = "Evidencia ficticia"
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def xlsm() -> bytes:
    return as_xlsm(xlsx())


def xlsx_with_vba() -> bytes:
    """Un .xlsx que declara la parte principal normal pero trae vbaProject.bin."""
    src = zipfile.ZipFile(BytesIO(xlsx()))
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            z.writestr(info, src.read(info))
        z.writestr("xl/vbaProject.bin", b"\xd0\xcf\x11\xe0fake")
    return out.getvalue()


def zip_bomb(unzipped_mb: int = 101) -> bytes:
    """Un .xlsx válido más una parte que descomprime a más de 100 MB (comprime a ~100 KB)."""
    src = zipfile.ZipFile(BytesIO(xlsx()))
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            z.writestr(info, src.read(info))
        z.writestr("xl/media/relleno.bin", b"\x00" * (unzipped_mb * 1024 * 1024))
    return out.getvalue()


def plain_zip() -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("leeme.txt", "hola")
    return out.getvalue()


OLE_DOC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512  # .doc/.xls antiguos y Office con contraseña
HTML = b"<!DOCTYPE html><html><body><script>alert(1)</script></body></html>"
SVG = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
EXE = b"MZ\x90\x00" + b"\x00" * 128


def as_xlsm(data: bytes) -> bytes:
    """Convierte un .xlsx en .xlsm (parte principal con macros y vbaProject.bin)."""
    src = zipfile.ZipFile(BytesIO(data))
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            part = src.read(info)
            if info.filename == "[Content_Types].xml":
                part = part.replace(
                    b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml", XLSM_MAIN.encode()
                )
            z.writestr(info, part)
        z.writestr("xl/vbaProject.bin", b"\xd0\xcf\x11\xe0fake")
    return out.getvalue()


OLE_TYPE = '<Default Extension="bin" ContentType="application/vnd.openxmlformats-officedocument.oleObject"/>'
ACTIVEX_TYPE = '<Override PartName="/xl/activeX/activeX1.xml" ContentType="application/vnd.ms-office.activeX+xml"/>'
CTRLPROP_TYPE = (
    '<Override PartName="/xl/ctrlProps/ctrlProp1.xml" ContentType="application/vnd.ms-excel.controlproperties+xml"/>'
)
XLSX_EMBED_TYPE = (
    '<Default Extension="xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/>'
)
XLSM_EMBED_TYPE = '<Default Extension="xlsm" ContentType="application/vnd.ms-excel.sheet.macroEnabled.12"/>'


def with_parts(data: bytes, parts: dict[str, bytes], extra_types: str = "") -> bytes:
    """Copia un OOXML añadiendo partes y declaraciones de tipo en [Content_Types].xml."""
    src = zipfile.ZipFile(BytesIO(data))
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            part = src.read(info)
            if info.filename == "[Content_Types].xml" and extra_types:
                part = part.replace(b"</Types>", extra_types.encode() + b"</Types>")
            z.writestr(info, part)
        for name, content in parts.items():
            z.writestr(name, content)
    return out.getvalue()


def docx_with_chart() -> bytes:
    """Word con un gráfico: su hoja de datos va incrustada como .xlsx en word/embeddings/."""
    return with_parts(
        docx(),
        {"word/charts/chart1.xml": b"<c:chartSpace/>", "word/embeddings/Microsoft_Excel_Worksheet.xlsx": xlsx()},
        XLSX_EMBED_TYPE,
    )


def docx_with_embedded_xlsm() -> bytes:
    return with_parts(docx(), {"word/embeddings/Microsoft_Excel_Macro-Enabled_Worksheet.xlsm": xlsm()}, XLSM_EMBED_TYPE)


def xlsx_with_form_controls() -> bytes:
    """Excel con controles de formulario comunes (casilla, lista): xl/ctrlProps, sin ActiveX."""
    return with_parts(xlsx(), {"xl/ctrlProps/ctrlProp1.xml": b'<formControlPr objectType="CheckBox"/>'}, CTRLPROP_TYPE)


def xlsx_with_ole_and_activex(data: bytes | None = None) -> bytes:
    return with_parts(
        data or xlsx(),
        {
            "xl/embeddings/oleObject1.bin": b"\xd0\xcf\x11\xe0fake",
            "xl/activeX/activeX1.xml": b"<ax:ocx/>",
            "xl/activeX/activeX1.bin": b"\xd0\xcf\x11\xe0fake",
        },
        OLE_TYPE + ACTIVEX_TYPE,
    )

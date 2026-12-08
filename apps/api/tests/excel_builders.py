"""Excel sintéticos para probar el importador (sin datos del cliente: nombres y textos ficticios)."""

import re
import zipfile
from io import BytesIO

import openpyxl

HISTORIC_HEADERS = ["#", "Actividades", "Evidencia esperada", "Responsable", "Fecha Inicio", "Fecha Fin", "x", "Status"]

CALIDAD_ROWS = [
    (1, "Actualizar manual de calidad", "Manual v3 aprobado", "Ana", "2026-10-01", "2026-10-05", None, "En Proceso"),
    (2, "Auditoría interna", "Informe", "Ana", "2026-10-01", "2026-12-15", None, "Completado"),
]


def historic_xlsx(rows=CALIDAD_ROWS, *, department: str = "CALIDAD") -> bytes:
    """Cronograma con los encabezados históricos (los que comparten RH y SSO)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cronograma"
    ws["C3"] = f"CRONOGRAMA DE ACTIVIDADES DEPARTAMENTO {department}"
    ws["H4"], ws["J4"] = "FECHA INICIO", "2026-10-01"
    for i, h in enumerate(HISTORIC_HEADERS):
        ws.cell(13, 2 + i, h)
    ws["B14"] = f"DEPARTAMENTO {department}"
    for r, row in enumerate(rows, start=15):
        for i, v in enumerate(row):
            ws.cell(r, 2 + i, v)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


TEMPLATE_HEADERS = ["N°", "Hallazgo", "Acción", "Evidencia", "Responsable", "Fecha inicio", "Fecha límite", "Estado"]


def template_xlsx(rows, *, header_row: int = 4) -> bytes:
    """Plantilla oficial: filas (n, hallazgo, accion, evidencia, responsable, inicio, limite, estado)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cronograma"
    ws["A1"] = "Plantilla oficial de plan de acción"
    for i, h in enumerate(TEMPLATE_HEADERS, start=1):
        ws.cell(header_row, i, h)
    for r, row in enumerate(rows, start=header_row + 1):
        for i, v in enumerate(row, start=1):
            ws.cell(r, i, v)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


INFRA_HEADERS = [
    "#",
    "DISTRITO ",
    "FINCA",
    "CATEGORÍA",
    "ACTIVIDAD",
    "Responsable",
    "PRIORIDAD ",
    "Fecha Inicio",
    "Fecha Fin",
    "Presupuesto",
    "Días restantes",
    "ESTADO",
    "Avance Real %",
    "Avance Esperado %",
    "Icono",
]

# (n, distrito, finca, categoría, actividad, responsable, prioridad, inicio, fin, estado): todo inventado
INFRA_ROWS = [
    (
        1,
        "Distrito Norte",
        "Finca Uno",
        "TECHOS",
        "Cambiar láminas del galpón",
        "Área Ficticia",
        "ALTA",
        None,
        None,
        "Sin Empezar",
    ),
    (
        2,
        "Distrito Norte",
        "Finca Dos",
        "LETRINAS",
        "Construir letrina",
        "Área Ficticia",
        "Media",
        None,
        None,
        "En Proceso",
    ),
    (3, "Distrito Sur", "Finca Tres", "COMEDORES", "Reparar comedor", "Otra Área", "baja", None, None, "Atrasado"),
    (
        4,
        "Distrito Sur",
        "Finca Tres",
        "TECHOS",
        "Pintar techo",
        "Otra Área",
        "Alta",
        "2026-10-01",
        "2026-11-15",
        "Completado",
    ),
]


def infra_xlsx(rows=INFRA_ROWS, *, header_row: int = 13) -> bytes:
    """Formato de Infraestructura: encabezado agrupado dos filas arriba (con "ACTIVIDAD" y "Fecha"), la fila real
    de encabezados y columnas que no se importan (presupuesto, días restantes, avances, icono)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cronograma"
    ws["E3"] = "PLAN DE INFRAESTRUCTURA (ficticio)"
    ws["L4"], ws["N4"] = "FECHA INICIO", "2026-09-01"
    for col, h in ((5, "CATEGORÍA"), (6, "ACTIVIDAD"), (7, "Responsable"), (10, "Fecha "), (13, "Estado")):
        ws.cell(header_row - 2, col, h)
    for i, h in enumerate(INFRA_HEADERS, start=2):
        ws.cell(header_row, i, h)
    for r, row in enumerate(rows, start=header_row + 1):
        n, dist, finca, cat, act, resp, prio, start, due, status = row
        for col, v in zip(range(2, 11), (n, dist, finca, cat, act, resp, prio, start, due), strict=True):
            ws.cell(r, col, v)
        ws.cell(r, 11, 1500)  # presupuesto: no se importa
        ws.cell(r, 13, status)
        ws.cell(r, 14, 1 if status == "Completado" else 0)  # avance real: fórmula del estado, no se importa
        ws.cell(r, 16, "x")  # icono
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def inflate(data: bytes) -> bytes:
    """Misma hoja con dimensiones declaradas enormes y una celda con formato en la última fila y columna de Excel
    (como deja Excel al dar formato a columnas enteras): pocas filas reales."""
    wb = openpyxl.load_workbook(BytesIO(data))
    ws = wb["Cronograma"]
    far = ws.cell(1_048_576, 16_384)
    far.number_format = "DD/MM/YYYY"
    buf = BytesIO()
    wb.save(buf)
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(buf.getvalue())) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            content = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                content = re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:XFD1048576"', content)
            zout.writestr(item, content)
    return out.getvalue()


def with_xml_entity_bomb(data: bytes) -> bytes:
    """Libro cuyo sharedStrings/workbook declara una entidad XML (lo que defusedxml rechaza)."""
    out = BytesIO()
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>'
        b'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">&lol2;</workbook>'
    )
    with zipfile.ZipFile(BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, bomb if item.filename == "xl/workbook.xml" else zin.read(item.filename))
    return out.getvalue()


def zip_bomb(data: bytes) -> bytes:
    """El mismo libro con un miembro que se descomprime a ~120 MB (muy comprimible: ocupa poco en el .xlsx)."""
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("xl/relleno.xml", b" " * (120 * 1024 * 1024))
    return out.getvalue()


# Contratistas (reglas-negocio §11): columnas de la hoja «Contratistas» del cliente, con datos ficticios.
CONTRACTOR_REAL_HEADERS = [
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
    "Origen del dato",
    "Qué cambió con el listado actualizado",
    "Revisar",
    "¿Datos correctos? (Sí / No)",
    "Corrección (si aplica)",
]


def contractors_xlsx(
    rows, *, headers=CONTRACTOR_REAL_HEADERS, header_row: int = 1, sheet: str = "Contratistas"
) -> bytes:
    """Una hoja con la fila de encabezados en `header_row` y las filas debajo (otra hoja «Cómo usar» delante)."""
    wb = openpyxl.Workbook()
    wb.active.title = "Cómo usar"
    wb.active["A1"] = "Instrucciones ficticias"
    ws = wb.create_sheet(sheet)
    for c, h in enumerate(headers, start=1):
        ws.cell(header_row, c, h)
    for r, row in enumerate(rows, start=header_row + 1):
        for c, v in enumerate(row, start=1):
            ws.cell(r, c, v)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()

"""Genera las plantillas oficiales de los importadores: `make template` (python -m app.cli.build_template).

- Planes: `app/importers/plantilla_plan_accion.xlsx`, servida por `GET /api/v1/imports/plantilla`. Encabezados
  normalizados (reglas-negocio §9): el importador la reconoce por ellos (`TEMPLATE_HEADERS` de excel_plan.py).
- Contratistas: `app/importers/plantilla_contratistas.xlsx`, servida por `GET /api/v1/contratistas/importar/plantilla`,
  con las columnas de la hoja «Contratistas» (reglas-negocio §11; `TEMPLATE_HEADERS` de excel_contractors.py).
Los dos .xlsx se guardan en git. Las filas de ejemplo son ficticias.
"""

from datetime import date
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from app.domain.contractors import CATEGORY_LABEL
from app.importers import excel_contractors
from app.importers.excel_plan import TEMPLATE_PATH

HEADERS = ("N°", "Hallazgo", "Acción", "Evidencia", "Responsable", "Fecha inicio", "Fecha límite", "Estado")
WIDTHS = (6, 45, 45, 35, 22, 14, 14, 14)
EXAMPLE = (
    1,
    "Ejemplo: no se evidencia registro de la capacitación anual en manejo de residuos.",
    "Ejemplo: programar y dictar la capacitación anual en manejo de residuos.",
    "Ejemplo: lista de asistencia firmada y material de la capacitación.",
    "Nombre del responsable",
    date(2026, 1, 15),
    date(2026, 3, 31),
    "Sin empezar",
)
HEADER_ROW = 4


def build(path: Path = TEMPLATE_PATH) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cronograma"
    ws["A1"] = "Plantilla oficial de plan de acción"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = (
        "Una fila por hallazgo. Obligatorias: Acción y Fecha límite. Hallazgo, Evidencia, Responsable, Fecha inicio "
        "y Estado son opcionales. Estado: Sin empezar, En proceso o Completado. No cambies los encabezados de la "
        "fila 4. El departamento se elige al importar. Borra la fila de ejemplo."
    )
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A2:H2")
    ws.row_dimensions[2].height = 45
    fill = PatternFill("solid", fgColor="2F6B3A")
    for c, (header, width) in enumerate(zip(HEADERS, WIDTHS, strict=True), start=1):
        cell = ws.cell(HEADER_ROW, c, header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        ws.column_dimensions[cell.column_letter].width = width
    for c, v in enumerate(EXAMPLE, start=1):
        cell = ws.cell(HEADER_ROW + 1, c, v)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if isinstance(v, date):
            cell.number_format = "DD/MM/YYYY"
    status = DataValidation(type="list", formula1='"Sin empezar,En proceso,Completado"', allow_blank=True)
    ws.add_data_validation(status)
    status.add(f"H{HEADER_ROW + 1}:H{HEADER_ROW + 500}")
    ws.freeze_panes = ws.cell(HEADER_ROW + 1, 1)
    wb.save(path)
    return path


CONTRACTOR_WIDTHS = (6, 22, 22, 24, 32, 32, 14, 28, 18, 22)
CONTRACTOR_EXAMPLE = (
    1,
    "Transporte de Fruta",
    "",
    "Transporte de fruta",
    "Ejemplo: Transportes Ficticios",
    "Nombre del contacto",
    "5555-0000",
    "contacto@example.com",
    "Finca de ejemplo",
    "Producción",
)


def build_contractors(path: Path = excel_contractors.TEMPLATE_PATH) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Contratistas"
    ws["A1"] = "Plantilla oficial de contratistas"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = (
        "Una fila por contratista. Obligatorias: Categoría y Empresa / nombre comercial. Si presta otro servicio, "
        "la otra categoría va en «También en». Las demás columnas son opcionales. No cambies los encabezados de la "
        "fila 4. Una empresa ya registrada no se importa (se edita en su ficha). Borra la fila de ejemplo."
    )
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A2:J2")
    ws.row_dimensions[2].height = 45
    fill = PatternFill("solid", fgColor="001A71")
    for c, (header, width) in enumerate(
        zip(excel_contractors.TEMPLATE_HEADERS, CONTRACTOR_WIDTHS, strict=True), start=1
    ):
        cell = ws.cell(HEADER_ROW, c, header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        ws.column_dimensions[cell.column_letter].width = width
    for c, v in enumerate(CONTRACTOR_EXAMPLE, start=1):
        ws.cell(HEADER_ROW + 1, c, v).alignment = Alignment(wrap_text=True, vertical="top")
    categories = ",".join(CATEGORY_LABEL.values())
    for col in ("B", "C"):
        dv = DataValidation(type="list", formula1=f'"{categories}"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{col}{HEADER_ROW + 1}:{col}{HEADER_ROW + 500}")
    ws.freeze_panes = ws.cell(HEADER_ROW + 1, 1)
    wb.save(path)
    return path


if __name__ == "__main__":
    print(build())
    print(build_contractors())

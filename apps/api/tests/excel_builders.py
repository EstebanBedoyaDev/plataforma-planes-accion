"""Excel sintéticos para probar el importador (sin datos del cliente: nombres y textos ficticios)."""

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

"""Plantilla oficial llena con filas ficticias para la prueba e2e de importación.

Uso: python make_template.py SALIDA.xlsx SUFIJO HOY(AAAA-MM-DD) RESPONSABLE
Parte de app/importers/plantilla_plan_accion.xlsx (el mismo archivo que descarga la web), borra la fila de ejemplo
y escribe 3 acciones con textos que llevan SUFIJO (único por ejecución: el archivo nunca es un duplicado).
"""

import sys
from datetime import date, timedelta
from pathlib import Path

import openpyxl

TEMPLATE = Path(__file__).resolve().parents[2] / "apps" / "api" / "app" / "importers" / "plantilla_plan_accion.xlsx"
HEADER_ROW = 4


def main(out: str, suffix: str, today_iso: str, responsible: str) -> None:
    today = date.fromisoformat(today_iso)
    wb = openpyxl.load_workbook(TEMPLATE)
    ws = wb["Cronograma"]
    rows = [
        (1, f"Hallazgo ficticio uno {suffix}", f"Accion importada uno {suffix}", "Registro", responsible, 0, 30, "Sin empezar"),
        (2, f"Hallazgo ficticio dos {suffix}", f"Accion importada dos {suffix}", "Fotos", responsible, 0, 60, "En proceso"),
        (3, None, f"Accion importada tres {suffix}", None, None, None, 90, None),
    ]
    for i, (n, finding, action, evidence, person, start, due, status) in enumerate(rows, start=HEADER_ROW + 1):
        values = [
            n,
            finding,
            action,
            evidence,
            person,
            today + timedelta(days=start) if start is not None else None,
            today + timedelta(days=due),
            status,
        ]
        for col, value in enumerate(values, start=1):
            ws.cell(row=i, column=col, value=value)
    wb.save(out)


if __name__ == "__main__":
    main(*sys.argv[1:5])

"""Plantilla oficial de contratistas llena con filas ficticias para la prueba e2e.

Uso: python make_contractors.py SALIDA.xlsx SUFIJO EXISTENTE
Parte de app/importers/plantilla_contratistas.xlsx (el mismo archivo que descarga la web), borra la fila de ejemplo y
escribe dos contratistas nuevos con SUFIJO (único por ejecución) y uno ya registrado (EXISTENTE), que se omite.
"""

import sys
from pathlib import Path

import openpyxl

TEMPLATE = Path(__file__).resolve().parents[2] / "apps" / "api" / "app" / "importers" / "plantilla_contratistas.xlsx"
HEADER_ROW = 4


def main(out: str, suffix: str, existing: str) -> None:
    wb = openpyxl.load_workbook(TEMPLATE)
    ws = wb["Contratistas"]
    ws.delete_rows(HEADER_ROW + 1, ws.max_row)
    headers = [c.value for c in ws[HEADER_ROW]]
    rows = [
        {
            "Categoría": "Riego",
            "Empresa / nombre comercial": f"Riegos Importados {suffix}",
            "También en": "Maquinaria",
            "Contacto (propietario o representante)": "Contacto ficticio",
            "Teléfono": "5555-0199",
            "Correo": "riegos@example.com",
            "Finca": "Finca Uno",
        },
        {"Categoría": "Comedores", "Empresa / nombre comercial": f"Comedor Importado {suffix}", "Correo": "no-es-correo"},
        {"Categoría": "Transporte de Fruta", "Empresa / nombre comercial": existing},
    ]
    for i, row in enumerate(rows, start=HEADER_ROW + 1):
        for j, h in enumerate(headers, start=1):
            if h in row:
                ws.cell(row=i, column=j, value=row[h])
    wb.save(out)


if __name__ == "__main__":
    main(*sys.argv[1:4])

---
description: Corre la vista previa del importador sobre un Excel y explica los hallazgos
argument-hint: <ruta.xlsx> [AAAA-MM-DD]
---
Ejecuta `cd apps/api && python -m app.importers.excel_plan $ARGUMENTS` y explica en español:
- perfil de columnas detectado y si parece correcto viendo 3 filas de ejemplo,
- responsables sin resolver,
- advertencias y actividades vencidas que el Excel no marcaba,
- si el archivo trae algo que el importador no soporta todavía (propón el cambio y su test).
No modifiques el archivo del cliente.

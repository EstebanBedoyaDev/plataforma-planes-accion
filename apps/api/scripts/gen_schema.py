"""Imprime el DDL MySQL de app/models.py (referencia; las migraciones reales van por Alembic)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.models import Base

print("-- Generado desde app/models.py (referencia; en el proyecto real usar Alembic)\n-- MySQL 8, utf8mb4\n")
for t in Base.metadata.sorted_tables:
    ddl = str(CreateTable(t).compile(dialect=mysql.dialect())).strip()
    print(ddl + " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;\n")
    for ix in sorted(t.indexes, key=lambda ix: ix.name):  # t.indexes es un set: orden estable entre ejecuciones
        print(str(CreateIndex(ix).compile(dialect=mysql.dialect())).strip() + ";")
    print()

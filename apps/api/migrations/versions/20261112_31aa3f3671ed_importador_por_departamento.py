"""Importador por departamento: alias únicos por (department_id, alias_normalized); lote con departamento obligatorio,
perfil y fecha de resolución (reglas-negocio §9).

Hasta la fase 4 nada escribía en responsible_aliases ni en import_batches: si tienen filas, la migración aborta en
vez de inventarles un departamento.

Revision ID: 31aa3f3671ed
Revises: 21b9ab2480ea
Create Date: 2026-11-12 00:02:32.986117

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "31aa3f3671ed"
down_revision: str | Sequence[str] | None = "21b9ab2480ea"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _count(sql: str) -> int:
    return op.get_bind().execute(sa.text(sql)).scalar_one()


def upgrade() -> None:
    """Upgrade schema."""
    for table in ("responsible_aliases", "import_batches"):
        if _count(f"SELECT COUNT(*) FROM {table}"):
            raise RuntimeError(
                f"{table} tiene filas: no se les puede asignar departamento automáticamente. "
                "Revísalas (o bórralas) antes de migrar."
            )
    op.add_column("import_batches", sa.Column("profile", sa.String(length=30), nullable=False))
    op.add_column("import_batches", sa.Column("resolved_at", sa.DateTime(), nullable=True))
    op.alter_column("import_batches", "department_id", existing_type=mysql.INTEGER(), nullable=False)
    op.add_column("responsible_aliases", sa.Column("department_id", sa.Integer(), nullable=False))
    op.drop_index(op.f("uq_responsible_aliases_alias_normalized"), table_name="responsible_aliases")
    op.create_unique_constraint(
        op.f("uq_responsible_aliases_department_id_alias_normalized"),
        "responsible_aliases",
        ["department_id", "alias_normalized"],
    )
    op.create_foreign_key(
        op.f("fk_responsible_aliases_department_id_departments"),
        "responsible_aliases",
        "departments",
        ["department_id"],
        ["id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    if _count(
        "SELECT COUNT(*) FROM (SELECT alias_normalized FROM responsible_aliases "
        "GROUP BY alias_normalized HAVING COUNT(*) > 1) AS d"
    ):
        raise RuntimeError(
            "Hay alias repetidos en varios departamentos: el esquema anterior exige alias únicos en la planta. "
            "Resuélvelos antes de bajar."
        )
    # Primero la FK: el único (department_id, alias_normalized) la sostiene (MySQL error 1553).
    op.drop_constraint(
        op.f("fk_responsible_aliases_department_id_departments"), "responsible_aliases", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("uq_responsible_aliases_department_id_alias_normalized"), "responsible_aliases", type_="unique"
    )
    op.create_index(
        op.f("uq_responsible_aliases_alias_normalized"), "responsible_aliases", ["alias_normalized"], unique=True
    )
    op.drop_column("responsible_aliases", "department_id")
    op.alter_column("import_batches", "department_id", existing_type=mysql.INTEGER(), nullable=True)
    op.drop_column("import_batches", "resolved_at")
    op.drop_column("import_batches", "profile")

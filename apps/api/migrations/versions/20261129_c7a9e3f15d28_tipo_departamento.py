"""Rediseño (decisión del cliente, 2026-11-29): tipo de departamento, áreas o infraestructura (dos tableros).

Columna nueva NOT NULL con valor por defecto en la base ("areas"): los departamentos existentes quedan como áreas y el
admin marca Infraestructura en Departamentos (docs/despliegue.md). Sin índice ni FK: el downgrade solo la quita (sin
error 1553 en MySQL).

Revision ID: c7a9e3f15d28
Revises: b4e1d7a2c9f3
Create Date: 2026-11-29 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7a9e3f15d28"
down_revision: str | Sequence[str] | None = "b4e1d7a2c9f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "departments",
        sa.Column(
            "kind",
            sa.Enum("areas", "infraestructura", name="department_kind"),
            nullable=False,
            server_default="areas",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("departments", "kind")

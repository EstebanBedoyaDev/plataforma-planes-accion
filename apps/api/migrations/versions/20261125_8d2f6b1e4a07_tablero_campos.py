"""Fase 8: fecha de finalización del plan y agrupadores de la acción (distrito, finca, categoría).

Columnas nuevas y nulas, sin índices: el downgrade solo las quita (sin error 1553 en MySQL).

Revision ID: 8d2f6b1e4a07
Revises: 7c4e2a91b3d5
Create Date: 2026-11-25 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8d2f6b1e4a07"
down_revision: str | Sequence[str] | None = "7c4e2a91b3d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("plans", sa.Column("end_date", sa.Date(), nullable=True))
    op.add_column("actions", sa.Column("district", sa.String(length=100), nullable=True))
    op.add_column("actions", sa.Column("farm", sa.String(length=100), nullable=True))
    op.add_column("actions", sa.Column("category", sa.String(length=100), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("actions", "category")
    op.drop_column("actions", "farm")
    op.drop_column("actions", "district")
    op.drop_column("plans", "end_date")

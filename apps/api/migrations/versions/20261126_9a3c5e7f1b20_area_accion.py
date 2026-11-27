"""Fase 8b: área de la acción (filtro "Área" de los tableros).

Columna nueva y nula, sin índice: el downgrade solo la quita (sin error 1553 en MySQL).

Revision ID: 9a3c5e7f1b20
Revises: 8d2f6b1e4a07
Create Date: 2026-11-26 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9a3c5e7f1b20"
down_revision: str | Sequence[str] | None = "8d2f6b1e4a07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("actions", sa.Column("area", sa.String(length=100), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("actions", "area")

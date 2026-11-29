"""Cumplimiento marcado por el aprobador (decisión del cliente, 2026-11-28): nota "Cómo se verificó".

Columna nueva y nula, sin índice ni FK: el downgrade solo la quita (sin error 1553 en MySQL).

Revision ID: b4e1d7a2c9f3
Revises: 9a3c5e7f1b20
Create Date: 2026-11-28 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4e1d7a2c9f3"
down_revision: str | Sequence[str] | None = "9a3c5e7f1b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("actions", sa.Column("completion_note", sa.String(length=500), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("actions", "completion_note")

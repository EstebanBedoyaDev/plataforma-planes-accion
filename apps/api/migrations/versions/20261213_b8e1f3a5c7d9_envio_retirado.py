"""Contratistas, fase 11 (reglas-negocio §11.5): estado `retirada` de un envío quitado por error antes de revisarlo.

Downgrade (MySQL): antes de quitar el valor del ENUM, las filas `retirada` pasan a `reemplazada` (el estado que más se
le parece: ya no es el último de su requisito ni cuenta como duplicado); si no, el ALTER fallaría o truncaría.

Revision ID: b8e1f3a5c7d9
Revises: a7c5e2d9b0f1
Create Date: 2026-12-13 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8e1f3a5c7d9"
down_revision: str | Sequence[str] | None = "a7c5e2d9b0f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("por_revisar", "aceptado", "rechazado", "reemplazada", "reabierta")
NEW = (*OLD, "retirada")


def _status(values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name="contractor_submission_status")


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("contractor_submissions") as batch:
        batch.alter_column("status", existing_type=_status(OLD), type_=_status(NEW), existing_nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE contractor_submissions SET status = 'reemplazada' WHERE status = 'retirada'")
    with op.batch_alter_table("contractor_submissions") as batch:
        batch.alter_column("status", existing_type=_status(NEW), type_=_status(OLD), existing_nullable=False)

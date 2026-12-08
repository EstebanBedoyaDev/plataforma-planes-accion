"""Contratistas, etapa 2 (decisiones 2026-12-08; reglas-negocio §11.5–§11.8): reabrir y «Vence el».

`contractor_submissions`: `expires_on` (vencimiento de un «Sí»), `reopened_by`/`reopened_at`/`reopen_reason` y el
estado nuevo `reabierta` en `contractor_submission_status`.

Downgrade (MySQL): antes de quitar el valor del ENUM, las filas `reabierta` pasan a `rechazado` (el estado que más se
le parece: vuelve a «falta»); si no, el ALTER fallaría o truncaría. La FK de `reopened_by` se quita antes que la
columna (su índice se va con ella; nunca un `drop_index` suelto, error 1553).

Revision ID: f4d2b8c6a1e3
Revises: e3c1a9b7d4f2
Create Date: 2026-12-08 00:00:01

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4d2b8c6a1e3"
down_revision: str | Sequence[str] | None = "e3c1a9b7d4f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("por_revisar", "aceptado", "rechazado", "reemplazada")
NEW = (*OLD, "reabierta")
FK = "fk_contractor_submissions_reopened_by_users"


def _status(values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name="contractor_submission_status")


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("contractor_submissions") as batch:
        batch.add_column(sa.Column("expires_on", sa.Date(), nullable=True))
        batch.add_column(sa.Column("reopened_by", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("reopened_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("reopen_reason", sa.String(length=500), nullable=True))
        batch.create_foreign_key(FK, "users", ["reopened_by"], ["id"])
        batch.alter_column("status", existing_type=_status(OLD), type_=_status(NEW), existing_nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE contractor_submissions SET status = 'rechazado' WHERE status = 'reabierta'")
    with op.batch_alter_table("contractor_submissions") as batch:
        batch.alter_column("status", existing_type=_status(NEW), type_=_status(OLD), existing_nullable=False)
        batch.drop_constraint(FK, type_="foreignkey")
        batch.drop_column("reopen_reason")
        batch.drop_column("reopened_at")
        batch.drop_column("reopened_by")
        batch.drop_column("expires_on")

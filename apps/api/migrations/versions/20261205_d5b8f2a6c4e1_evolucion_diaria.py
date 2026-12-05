"""Evolución diaria del cumplimiento (decisión del cliente, 2026-12-05; reglas-negocio §4.2).

`action_snapshots`: una foto por acción y día de la planta (estado, avance y fechas; nunca la condición ni textos).
`snapshot_runs`: un día de fotos ya tomado (`snapshot_for` único), patrón de `alert_runs`. Tablas nuevas, sin datos:
el job las llena (y la primera vez reconstruye los días anteriores desde `audit_log`).

Downgrade (MySQL, error 1553): solo `drop_table`, que se lleva la FK y el índice `ix_action_snapshots_action_id` que
la sostiene juntos; nunca un `drop_index` suelto.

Revision ID: d5b8f2a6c4e1
Revises: c7a9e3f15d28
Create Date: 2026-12-05 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5b8f2a6c4e1"
down_revision: str | Sequence[str] | None = "c7a9e3f15d28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = ("pendiente", "en_progreso", "en_revision", "completada", "cancelada")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "action_snapshots",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("action_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.Enum(*STATUSES, name="snapshot_status"), nullable=False),
        sa.Column("progress_pct", sa.Integer(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["action_id"], ["actions.id"], name=op.f("fk_action_snapshots_action_id_actions")),
        sa.PrimaryKeyConstraint("day", "action_id", name=op.f("pk_action_snapshots")),
    )
    op.create_index(op.f("ix_action_snapshots_action_id"), "action_snapshots", ["action_id"], unique=False)
    op.create_table(
        "snapshot_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("snapshot_for", sa.Date(), nullable=False),
        sa.Column("actions", sa.Integer(), nullable=False),
        sa.Column("reconstructed", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_snapshot_runs")),
        sa.UniqueConstraint("snapshot_for", name=op.f("uq_snapshot_runs_snapshot_for")),
    )


def downgrade() -> None:
    """Downgrade schema. Borra las fotos (la historia anterior se puede volver a reconstruir desde audit_log)."""
    op.drop_table("snapshot_runs")
    op.drop_table("action_snapshots")

"""Compromisos de contratistas como plan de acción (decisión del cliente, 2026-12-08; reglas-negocio §11.10).

- `departments.kind`: tipo nuevo `contratistas` (el departamento de los compromisos, fuera de los indicadores).
- `contractor_settings` (una fila, `id = 1`, creada aquí): plan de compromisos y su responsable.
- `contractor_commitments`: vínculo de un «No» aceptado con su acción.

Downgrade (MySQL): antes de quitar el valor del ENUM, los departamentos `contratistas` pasan a `areas` (si no, el ALTER
fallaría o truncaría). Las tablas se borran enteras: su índice compuesto sostiene la FK de `contractor_id` y un
`drop_index` suelto daría el error 1553.

Revision ID: a7c5e2d9b0f1
Revises: f4d2b8c6a1e3
Create Date: 2026-12-08 00:00:02

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c5e2d9b0f1"
down_revision: str | Sequence[str] | None = "f4d2b8c6a1e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("areas", "infraestructura")
NEW = (*OLD, "contratistas")


def _kind(values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name="department_kind")


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column(
        "departments",
        "kind",
        existing_type=_kind(OLD),
        type_=_kind(NEW),
        existing_nullable=False,
        existing_server_default=sa.text("'areas'"),
    )
    op.create_table(
        "contractor_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("commitments_plan_id", sa.Integer(), nullable=True),
        sa.Column("commitments_responsible_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["commitments_plan_id"], ["plans.id"], name=op.f("fk_contractor_settings_commitments_plan_id_plans")
        ),
        sa.ForeignKeyConstraint(
            ["commitments_responsible_id"],
            ["users.id"],
            name=op.f("fk_contractor_settings_commitments_responsible_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contractor_settings")),
    )
    op.create_table(
        "contractor_commitments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("contractor_id", sa.Integer(), nullable=False),
        sa.Column("requirement_key", sa.String(length=60), nullable=False),
        sa.Column("action_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["action_id"], ["actions.id"], name=op.f("fk_contractor_commitments_action_id_actions")
        ),
        sa.ForeignKeyConstraint(
            ["contractor_id"], ["contractors.id"], name=op.f("fk_contractor_commitments_contractor_id_contractors")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contractor_commitments")),
        sa.UniqueConstraint("action_id", name=op.f("uq_contractor_commitments_action_id")),
    )
    op.create_index(
        "ix_contractor_commitments_req", "contractor_commitments", ["contractor_id", "requirement_key"], unique=False
    )
    # La fila única ya existe: así el primer cerrojo (FOR UPDATE) siempre bloquea una fila y no solo un hueco
    op.execute("INSERT INTO contractor_settings (id, updated_at) VALUES (1, CURRENT_TIMESTAMP)")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("contractor_commitments")
    op.drop_table("contractor_settings")
    op.execute("UPDATE departments SET kind = 'areas' WHERE kind = 'contratistas'")
    op.alter_column(
        "departments",
        "kind",
        existing_type=_kind(NEW),
        type_=_kind(OLD),
        existing_nullable=False,
        existing_server_default=sa.text("'areas'"),
    )

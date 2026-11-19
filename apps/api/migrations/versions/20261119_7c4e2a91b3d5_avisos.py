"""Avisos (reglas-negocio §5, fase 7): `notifications` pasa a una fila por aviso y destinatario con el estado del
correo, y `alert_runs` registra cada ejecución del job (y el día de la planta ya generado).

`notifications` no se usó hasta la fase 7: el upgrade aborta si tiene filas (las columnas nuevas son NOT NULL sin
default en la base). El downgrade borra los avisos (la columna `channel` vuelve sin datos útiles).

Índices en el downgrade (MySQL, error 1553): `ix_notifications_user_id` sostiene la FK de `user_id` y no se toca;
`ix_notifications_user_created` se puede borrar porque esa FK sigue teniendo su índice propio; la FK de `plan_id` se
borra antes que su índice.

Revision ID: 7c4e2a91b3d5
Revises: 5e7a1c2d9b40
Create Date: 2026-11-19 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c4e2a91b3d5"
down_revision: str | Sequence[str] | None = "5e7a1c2d9b40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMAIL_STATUS = sa.Enum(
    "pendiente", "enviando", "enviado", "fallido", "descartado", "sin_confirmar", name="email_status"
)


def upgrade() -> None:
    """Upgrade schema."""
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM notifications")).scalar():
        raise RuntimeError(
            "notifications tiene filas: esta migración espera la tabla vacía (sin uso antes de la fase 7)"
        )
    op.drop_column("notifications", "channel")
    op.add_column("notifications", sa.Column("plan_id", sa.Integer(), nullable=True))
    op.add_column("notifications", sa.Column("for_date", sa.Date(), nullable=True))
    op.add_column("notifications", sa.Column("data", sa.JSON(), nullable=True))
    op.add_column("notifications", sa.Column("email_status", EMAIL_STATUS, nullable=False))
    op.add_column("notifications", sa.Column("attempts", sa.Integer(), nullable=False))
    op.add_column("notifications", sa.Column("last_error_code", sa.String(length=20), nullable=True))
    op.add_column("notifications", sa.Column("claimed_at", sa.DateTime(), nullable=True))
    op.add_column("notifications", sa.Column("email_ref", sa.String(length=36), nullable=True))
    # created_at: lo fija el servicio (utcnow), como el resto de marcas de tiempo nuevas.
    op.alter_column(
        "notifications", "created_at", existing_type=sa.DateTime(), server_default=None, existing_nullable=False
    )
    op.create_foreign_key(op.f("fk_notifications_plan_id_plans"), "notifications", "plans", ["plan_id"], ["id"])
    op.create_index(op.f("ix_notifications_plan_id"), "notifications", ["plan_id"], unique=False)
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"], unique=False)
    op.create_index("ix_notifications_email_status_user", "notifications", ["email_status", "user_id"], unique=False)

    op.create_table(
        "alert_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("generated_for", sa.Date(), nullable=True),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("sent", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("discarded", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alert_runs")),
        sa.UniqueConstraint("generated_for", name=op.f("uq_alert_runs_generated_for")),
    )


def downgrade() -> None:
    """Downgrade schema. Borra los avisos: `channel` no se puede reconstruir."""
    op.drop_table("alert_runs")
    op.execute("DELETE FROM notifications")
    op.drop_index("ix_notifications_email_status_user", table_name="notifications")
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.drop_constraint(op.f("fk_notifications_plan_id_plans"), "notifications", type_="foreignkey")
    op.drop_index(op.f("ix_notifications_plan_id"), table_name="notifications")
    op.alter_column(
        "notifications",
        "created_at",
        existing_type=sa.DateTime(),
        server_default=sa.text("now()"),
        existing_nullable=False,
    )
    for column in ("email_ref", "claimed_at", "last_error_code", "attempts", "email_status", "data", "for_date"):
        op.drop_column("notifications", column)
    op.drop_column("notifications", "plan_id")
    op.add_column("notifications", sa.Column("channel", sa.Enum("app", "email", name="channel"), nullable=False))

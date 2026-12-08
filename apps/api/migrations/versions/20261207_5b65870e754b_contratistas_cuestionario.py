"""Contratistas, cuestionario (fase 10, PR 2; reglas-negocio §11.5–§11.6): envíos y sus archivos.

- `contractor_submissions`: una respuesta a un requisito del CUM-FOR-RSPO-01 (sí/no/N/A, fecha de compromiso,
  explicación u observación) con su revisión. Nada se borra.
- `contractor_files`: archivos de un «Sí» (UUID en disco, como las evidencias).

Downgrade: solo `drop_table` (al borrar la tabla se van sus índices; un `drop_index` suelto sobre un índice que
sostiene una FK falla en MySQL, error 1553).

Revision ID: 5b65870e754b
Revises: b8875a826f22
Create Date: 2026-12-07 19:29:15.858096

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5b65870e754b"
down_revision: str | Sequence[str] | None = "b8875a826f22"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "contractor_submissions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("contractor_id", sa.Integer(), nullable=False),
        sa.Column("requirement_key", sa.String(length=60), nullable=False),
        sa.Column("answer", sa.Enum("si", "no", "na", name="contractor_answer"), nullable=False),
        sa.Column("commitment_date", sa.Date(), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column(
            "status",
            sa.Enum("por_revisar", "aceptado", "rechazado", "reemplazada", name="contractor_submission_status"),
            nullable=False,
        ),
        sa.Column("submitted_by", sa.Integer(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("review_comment", sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(
            ["contractor_id"], ["contractors.id"], name=op.f("fk_contractor_submissions_contractor_id_contractors")
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"], ["users.id"], name=op.f("fk_contractor_submissions_reviewed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["submitted_by"], ["users.id"], name=op.f("fk_contractor_submissions_submitted_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contractor_submissions")),
    )
    op.create_index(
        "ix_contractor_submissions_req", "contractor_submissions", ["contractor_id", "requirement_key"], unique=False
    )
    op.create_index(op.f("ix_contractor_submissions_status"), "contractor_submissions", ["status"], unique=False)
    op.create_table(
        "contractor_files",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=36), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("uploaded_by", sa.Integer(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["contractor_submissions.id"],
            name=op.f("fk_contractor_files_submission_id_contractor_submissions"),
        ),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], name=op.f("fk_contractor_files_uploaded_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contractor_files")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_contractor_files_storage_key")),
    )
    op.create_index(op.f("ix_contractor_files_submission_id"), "contractor_files", ["submission_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("contractor_files")
    op.drop_table("contractor_submissions")

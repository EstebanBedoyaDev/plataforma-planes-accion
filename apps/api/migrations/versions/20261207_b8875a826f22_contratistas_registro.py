"""Contratistas, etapa 1: registro (decisiones del cliente 2026-12-05 y 2026-12-07; reglas-negocio §11).

- `users.contractor_manager` / `contractor_reviewer`: marcas de gestor y revisor de contratistas (falso por defecto).
- `contractor_topic_reviewers`: revisores por tema.
- `contractors` (ficha, sección 0 del formato) y `contractor_categories` (las 7 categorías fijas).
- `contractor_contracts`: contratos en PDF con número y vigencia (historia; el archivo como una evidencia).
- `contractor_import_batches`: vista previa → confirmación del importador de contratistas (sin el archivo).
Tablas nuevas y columnas con valor por defecto: no cambia datos existentes.

Downgrade (MySQL, error 1553): solo `drop_table` y `drop_column`, que se llevan las FK y sus índices juntos; nunca un
`drop_index` suelto. Borra los contratistas cargados.

Revision ID: b8875a826f22
Revises: d5b8f2a6c4e1
Create Date: 2026-12-07 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8875a826f22"
down_revision: str | Sequence[str] | None = "d5b8f2a6c4e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "contractor_import_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "status", sa.Enum("preview", "confirmado", "descartado", name="contractor_import_status"), nullable=False
        ),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_contractor_import_batches_created_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contractor_import_batches")),
    )
    op.create_index(op.f("ix_contractor_import_batches_sha256"), "contractor_import_batches", ["sha256"], unique=False)
    op.create_table(
        "contractor_topic_reviewers",
        sa.Column(
            "topic",
            sa.Enum("legal", "laboral", "sso", "ambiental", "trazabilidad", name="contractor_topic"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_contractor_topic_reviewers_user_id_users")),
        sa.PrimaryKeyConstraint("topic", "user_id", name=op.f("pk_contractor_topic_reviewers")),
    )
    op.create_index(
        op.f("ix_contractor_topic_reviewers_user_id"), "contractor_topic_reviewers", ["user_id"], unique=False
    )
    op.create_table(
        "contractors",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("name_key", sa.String(length=160), nullable=False),
        sa.Column("contact_name", sa.String(length=160), nullable=True),
        sa.Column("phone", sa.String(length=60), nullable=True),
        sa.Column("email", sa.String(length=190), nullable=True),
        sa.Column("farm", sa.String(length=100), nullable=True),
        sa.Column("user_area", sa.String(length=100), nullable=True),
        sa.Column("service", sa.String(length=160), nullable=True),
        sa.Column("legal_name", sa.String(length=200), nullable=True),
        sa.Column("tax_id", sa.String(length=30), nullable=True),
        sa.Column("legal_representative", sa.String(length=160), nullable=True),
        sa.Column("workers_assigned", sa.Integer(), nullable=True),
        sa.Column("workers_total", sa.Integer(), nullable=True),
        sa.Column("uses_subcontractors", sa.Boolean(), nullable=True),
        sa.Column("subcontractors", sa.String(length=500), nullable=True),
        sa.Column(
            "activity_scope",
            sa.Enum("cultivo_extractora", "cadena_suministro", "servicio_general", name="contractor_scope"),
            nullable=True,
        ),
        sa.Column("risk_level", sa.Enum("medio", "alto", "critico", name="contractor_risk"), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("template_code", sa.String(length=30), nullable=False),
        sa.Column("template_version", sa.String(length=10), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_contractors_created_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contractors")),
        sa.UniqueConstraint("name_key", name=op.f("uq_contractors_name_key")),
    )
    op.create_table(
        "contractor_categories",
        sa.Column("contractor_id", sa.Integer(), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "transporte_fruta",
                "transporte_aceite",
                "transporte_personal",
                "maquinaria",
                "comedores",
                "seguridad",
                "riego",
                name="contractor_category",
            ),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["contractor_id"], ["contractors.id"], name=op.f("fk_contractor_categories_contractor_id_contractors")
        ),
        sa.PrimaryKeyConstraint("contractor_id", "category", name=op.f("pk_contractor_categories")),
    )
    op.create_table(
        "contractor_contracts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("contractor_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(length=60), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=36), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("uploaded_by", sa.Integer(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["contractor_id"], ["contractors.id"], name=op.f("fk_contractor_contracts_contractor_id_contractors")
        ),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], name=op.f("fk_contractor_contracts_uploaded_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contractor_contracts")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_contractor_contracts_storage_key")),
    )
    op.create_index(
        op.f("ix_contractor_contracts_contractor_id"), "contractor_contracts", ["contractor_id"], unique=False
    )
    op.add_column("users", sa.Column("contractor_manager", sa.Boolean(), server_default="0", nullable=False))
    op.add_column("users", sa.Column("contractor_reviewer", sa.Boolean(), server_default="0", nullable=False))


def downgrade() -> None:
    """Downgrade schema. Borra el módulo de contratistas y sus datos (los archivos de contratos quedan en disco)."""
    op.drop_column("users", "contractor_reviewer")
    op.drop_column("users", "contractor_manager")
    op.drop_table("contractor_contracts")
    op.drop_table("contractor_categories")
    op.drop_table("contractors")
    op.drop_table("contractor_topic_reviewers")
    op.drop_table("contractor_import_batches")

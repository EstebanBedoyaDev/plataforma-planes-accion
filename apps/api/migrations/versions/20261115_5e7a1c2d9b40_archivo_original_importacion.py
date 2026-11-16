"""Archivo original de la importación (reglas-negocio §9, fase 5): clave de almacenamiento, tamaño y tipo en
import_batches. Nulos en vistas previas y en las importaciones anteriores a la fase 5 (no tienen archivo).

El índice único de storage_key no sostiene ninguna FK: el downgrade puede borrarlo en MySQL (sin error 1553).

Revision ID: 5e7a1c2d9b40
Revises: 31aa3f3671ed
Create Date: 2026-11-15 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5e7a1c2d9b40"
down_revision: str | Sequence[str] | None = "31aa3f3671ed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("import_batches", sa.Column("storage_key", sa.String(length=36), nullable=True))
    op.add_column("import_batches", sa.Column("size_bytes", sa.Integer(), nullable=True))
    op.add_column("import_batches", sa.Column("mime_type", sa.String(length=120), nullable=True))
    op.create_unique_constraint(op.f("uq_import_batches_storage_key"), "import_batches", ["storage_key"])


def downgrade() -> None:
    """Downgrade schema. Los archivos guardados quedan en STORAGE_DIR sin referencia: no se borran aquí."""
    op.drop_constraint(op.f("uq_import_batches_storage_key"), "import_batches", type_="unique")
    op.drop_column("import_batches", "mime_type")
    op.drop_column("import_batches", "size_bytes")
    op.drop_column("import_batches", "storage_key")

"""Alerta de correos detenidos (decisión del cliente, 2026-12-08; reglas-negocio §5.4).

`alert_runs.stopped_code`: código SMTP con que se detuvo el envío de una ejecución (autenticación, cuota diaria,
remitente rechazado); hasta ahora solo quedaba en el diff de `audit_log`. Columna nueva, nullable y sin índices: el
downgrade solo la quita.

Revision ID: e3c1a9b7d4f2
Revises: 5b65870e754b
Create Date: 2026-12-08 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e3c1a9b7d4f2"
down_revision: str | Sequence[str] | None = "5b65870e754b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("alert_runs", sa.Column("stopped_code", sa.String(length=20), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("alert_runs", "stopped_code")

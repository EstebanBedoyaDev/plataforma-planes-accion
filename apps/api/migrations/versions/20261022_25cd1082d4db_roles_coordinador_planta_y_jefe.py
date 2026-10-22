"""Roles v0.3: global_role gana coordinador_planta; user_departments.role "coordinador" pasa a "jefe".

El cambio de nombre se hace en tres pasos (ENUM ampliado → UPDATE → ENUM final) para conservar los datos.
El downgrade aborta si hay coordinadores de planta: el esquema anterior no tiene ese valor y bajarlos a
"usuario" les quitaría el rol sin aviso.

Revision ID: 25cd1082d4db
Revises: 361d85e897ea
Create Date: 2026-10-22 12:50:29.564809

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

# revision identifiers, used by Alembic.
revision: str = "25cd1082d4db"
down_revision: str | Sequence[str] | None = "361d85e897ea"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GLOBAL_OLD = ("admin", "gerencia", "usuario")
GLOBAL_NEW = ("admin", "coordinador_planta", "gerencia", "usuario")
DEPT_OLD = ("coordinador", "responsable", "consulta")
DEPT_BOTH = ("coordinador", "jefe", "responsable", "consulta")
DEPT_NEW = ("jefe", "responsable", "consulta")


def _alter_dept_role(old: tuple[str, ...], new: tuple[str, ...]) -> None:
    op.alter_column(
        "user_departments",
        "role",
        existing_type=sa.Enum(*old, name="dept_role"),
        type_=sa.Enum(*new, name="dept_role"),
        existing_nullable=False,
    )


def _alter_global_role(old: tuple[str, ...], new: tuple[str, ...]) -> None:
    op.alter_column(
        "users",
        "global_role",
        existing_type=sa.Enum(*old, name="global_role"),
        type_=sa.Enum(*new, name="global_role"),
        existing_nullable=False,
    )


def upgrade() -> None:
    _alter_global_role(GLOBAL_OLD, GLOBAL_NEW)
    _alter_dept_role(DEPT_OLD, DEPT_BOTH)
    op.execute("UPDATE user_departments SET role = 'jefe' WHERE role = 'coordinador'")
    _alter_dept_role(DEPT_BOTH, DEPT_NEW)


def downgrade() -> None:
    n = 0
    if (
        not context.is_offline_mode()
    ):  # con --sql no hay conexión: la comprobación queda a cargo de quien aplique el SQL
        n = (
            op.get_bind()
            .execute(sa.text("SELECT COUNT(*) FROM users WHERE global_role = 'coordinador_planta'"))
            .scalar()
        )
    if n:
        raise RuntimeError(
            f"No se puede revertir: hay {n} usuario(s) con global_role = 'coordinador_planta', que no existe en el "
            "esquema anterior. Reasígnalos a mano antes de bajar esta migración."
        )
    _alter_dept_role(DEPT_NEW, DEPT_BOTH)
    op.execute("UPDATE user_departments SET role = 'coordinador' WHERE role = 'jefe'")
    _alter_dept_role(DEPT_BOTH, DEPT_OLD)
    _alter_global_role(GLOBAL_NEW, GLOBAL_OLD)

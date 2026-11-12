"""Importador de Excel (docs/reglas-negocio.md §9): vista previa → confirmación humana → commit transaccional.

Solo el coordinador de planta importa (`can_manage_plans`). "Hoy" lo pasa el router (`plant_today_dep`): la API no
acepta otra fecha de corte; `as_of` queda para el CLI (`make import-check`).
"""

from datetime import date

from app.domain import permissions as p
from app.importers.excel_plan import ImportError_, ImportPreview, parse_workbook
from app.models import User
from app.services.actors import actor_of
from app.services.errors import Forbidden, Invalid


def ensure_can_import(actor: User) -> None:
    """Se comprueba antes de leer el archivo: de quien no puede importar no se analiza nada."""
    if not p.can_manage_plans(actor_of(actor)):
        raise Forbidden


def preview(actor: User, *, data: bytes, file_name: str, today: date) -> ImportPreview:
    ensure_can_import(actor)
    try:
        return parse_workbook(data, file_name, as_of=today)
    except ImportError_ as e:
        raise Invalid(str(e)) from e

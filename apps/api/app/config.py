"""Configuración. La fecha de 'hoy' se calcula SIEMPRE en la zona horaria de la planta."""

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

# Por confirmar con el cliente (país de la planta). Guatemala = America/Guatemala (UTC-6).
PLANT_TZ = ZoneInfo(os.getenv("PLANT_TZ", "America/Guatemala"))


def plant_today() -> date:
    return datetime.now(tz=PLANT_TZ).date()

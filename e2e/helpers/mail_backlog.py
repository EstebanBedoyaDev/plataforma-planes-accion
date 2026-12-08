"""Aviso con el correo pendiente desde hace 3 horas, para la prueba e2e de la alerta de correos (2026-12-08).

Uso (con cwd = apps/api y el entorno de la API e2e): python mail_backlog.py crear|borrar
Solo en la BD e2e (planes_e2e); `borrar` quita únicamente el aviso que crea `crear` (clave fija).
"""

import os
import sys
from datetime import timedelta

sys.path.insert(0, os.getcwd())  # apps/api: el paquete app

from sqlalchemy import delete, select  # noqa: E402

from app.config import get_settings, utcnow  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Notification, Plan, User  # noqa: E402

KEY = "e2e-correo-atrasado"


def main(cmd: str) -> None:
    if "planes_e2e" not in get_settings().database_url:
        raise SystemExit("Solo para la BD e2e")
    with SessionLocal() as db:
        db.execute(delete(Notification).where(Notification.dedupe_key == KEY))
        if cmd == "crear":
            # Un destinatario válido (el admin nunca recibe avisos): el responsable del seed e2e
            user_id = db.scalar(select(User.id).where(User.email == "responsable1.rh@example.com"))
            db.add(
                Notification(
                    user_id=user_id,
                    plan_id=db.scalar(select(Plan.id).where(Plan.title == "Plan de acción RH (prueba)")),
                    kind="fechas_cambiadas",  # aviso de plan sin acción concreta: no apunta a nada inventado
                    dedupe_key=KEY,
                    created_at=utcnow() - timedelta(hours=3),
                    email_status="pendiente",
                    data={"acciones": []},
                )
            )
        db.commit()


if __name__ == "__main__":
    main(sys.argv[1])

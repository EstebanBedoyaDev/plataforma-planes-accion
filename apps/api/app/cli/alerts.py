"""Job de avisos: `python -m app.cli.alerts` (cron cada 15 min; `make alerts` a mano). Reglas: reglas-negocio §5.4.

- Genera los avisos de plazos y los resúmenes una vez por día de la planta, desde `ALERTS_TIME` (hora de la
  planta), y en cada ejecución envía los correos pendientes.
- Una sola ejecución a la vez: cerrojo con nombre de MySQL (`GET_LOCK`), en una conexión propia que se mantiene
  toda la ejecución. Si está tomado, termina sin hacer nada (salida 0: cron vuelve en 15 minutos).
- Fuera de producción solo envía a un servidor SMTP local (Mailpit); con cualquier otro se niega.
- Opciones solo de desarrollo (se niegan con ENV=production): `--fecha AAAA-MM-DD` e `--ignorar-hora`.
  `--simular` muestra los conteos sin escribir ni enviar.
- Antes de los avisos, en el mismo cerrojo y a cualquier hora, toma las fotos diarias de la evolución del
  cumplimiento (reglas-negocio §4.2, `services/progress_history.take`): días pendientes hasta ayer. Si fallan, se
  registra solo el tipo de error y los avisos siguen.
- Salida: una línea con los conteos (sin direcciones, nombres ni textos). Código 1 si el servidor SMTP detuvo el
  envío (autenticación o cuota), para que cron lo informe.
"""

import argparse
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings, utcnow
from app.mailer import MailNotAllowed, SmtpSender, ensure_allowed
from app.services import alerts, progress_history

LOCK_NAME = "planes_alertas"
log = logging.getLogger("app.alerts")


@contextmanager
def single_run(engine: Engine) -> Iterator[bool]:
    """True si esta ejecución tiene el cerrojo. En SQLite (tests) no hay cerrojo: siempre True."""
    if engine.dialect.name != "mysql":
        yield True
        return
    with engine.connect() as conn:
        got = conn.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": LOCK_NAME}).scalar() == 1
        try:
            yield got
        finally:
            if got:
                conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": LOCK_NAME})


def _snapshots(
    session_factory: sessionmaker[Session], *, today: date, simulate: bool
) -> progress_history.SnapshotResult | None:
    """Fotos diarias (§4.2). Un fallo no detiene los avisos; el log lleva solo el tipo de error (nunca datos)."""
    try:
        with session_factory() as db:
            return progress_history.take(db, today=today, now=utcnow(), simulate=simulate)
    except Exception as e:  # noqa: BLE001
        log.error("fotos de la evolución no tomadas: %s", type(e).__name__)
        return None


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Genera y envía los avisos de la plataforma.")
    parser.add_argument("--fecha", type=date.fromisoformat, help="solo desarrollo: día simulado de la planta")
    parser.add_argument("--ignorar-hora", action="store_true", help="solo desarrollo: genera aunque no sea ALERTS_TIME")
    parser.add_argument("--simular", action="store_true", help="muestra los conteos sin escribir ni enviar")
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    plant_now: datetime | None = None,
) -> int:
    args = _parse(argv)
    settings = settings or get_settings()
    if settings.env == "production" and (args.fecha or args.ignorar_hora):
        print("--fecha e --ignorar-hora son solo para desarrollo: con ENV=production se niegan.", file=sys.stderr)
        return 2
    try:
        ensure_allowed(settings)  # el job nunca acepta un servidor externo fuera de producción
    except MailNotAllowed as e:
        print(str(e), file=sys.stderr)
        return 2

    plant_now = plant_now or datetime.now(tz=settings.tz)
    today = args.fecha or plant_now.date()
    generate_today = args.ignorar_hora or plant_now.time() >= settings.alerts_time
    if session_factory is None:
        from app.db import SessionLocal

        session_factory = SessionLocal
    engine = session_factory.kw["bind"]

    with single_run(engine) as got:
        if not got:
            print("Otra ejecución del job de avisos está en curso: esta termina sin hacer nada.")
            return 0
        snapshot = _snapshots(session_factory, today=today, simulate=args.simular)
        with session_factory() as db, SmtpSender(settings) as sender:
            result = alerts.run(
                db,
                sender,
                settings,
                today=today,
                now=utcnow(),
                generate_today=generate_today,
                simulate=args.simular,
            )
    if not generate_today:
        print(f"Aún no son las {settings.alerts_time:%H:%M} en la planta: solo se enviaron los pendientes.")
    if snapshot is not None:
        print(f"Fotos de la evolución: {snapshot.days} día(s), {snapshot.rows} fila(s).")
    print(result.summary_line())
    return 1 if result.stopped_code else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    sys.exit(main())

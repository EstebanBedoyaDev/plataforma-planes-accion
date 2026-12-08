"""Alerta de correos detenidos (decisión del cliente, 2026-12-08; reglas-negocio §5.4).

El 30/11 el envío falló cinco días sin que nadie lo notara. El admin y los Aprobadores ven un aviso en la app si hay
avisos con el correo pendiente desde hace **más de 2 horas** (el job corre cada 15 min) o si la **última ejecución
que intentó enviar** terminó mal: con el envío detenido (autenticación, cuota diaria o remitente rechazado) o sin
ningún correo enviado y alguno fallido (un 4xx en cada correo los lleva a `fallido` en unos 45 min, antes de las 2 h).
Solo una fecha y un conteo: ningún dato personal. Puro: `now` inyectado.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

STALE_AFTER = timedelta(hours=2)


def run_went_wrong(*, stopped_code: str | None, sent: int, failed: int) -> bool:
    """La ejecución se detuvo, o no envió nada y algo falló."""
    return stopped_code is not None or (sent == 0 and failed > 0)


@dataclass(frozen=True)
class MailAlert:
    since: datetime  # UTC sin tzinfo: el pendiente más antiguo
    pending: int


def mail_alert(
    *, oldest_pending_at: datetime | None, pending: int, last_run_stopped: bool, now: datetime
) -> MailAlert | None:
    """Sin pendientes no hay nada que avisar: lo que falló ya quedó en `fallido`, con su código."""
    if not pending or oldest_pending_at is None:
        return None
    if last_run_stopped or now - oldest_pending_at > STALE_AFTER:
        return MailAlert(since=oldest_pending_at, pending=pending)
    return None

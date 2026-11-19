"""Envío de correo por SMTP con smtplib (reglas-negocio §5.3 y §5.4), sin dependencias nuevas.

- Fuera de producción solo se envía a un servidor local (Mailpit): `ensure_allowed`. `make mail-test` puede
  saltárselo solo con una bandera explícita; el job nunca.
- La contraseña SMTP nunca sale en logs, errores ni respuestas (`SecretStr`; las excepciones de smtplib no se
  registran ni se convierten en texto).
- De un error SMTP se conserva solo el código (numérico, o el extendido "5.4.5"), nunca el texto del servidor: puede
  repetir la dirección del destinatario. `classify` decide si se reintenta, se detiene el envío o falla el aviso.
"""

import re
import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from enum import StrEnum

from app.config import Settings, is_local_host


class MailNotAllowed(Exception):
    """La configuración no permite enviar desde este entorno (mensaje en español, sin datos sensibles)."""


def ensure_allowed(settings: Settings, *, allow_external: bool = False) -> None:
    if settings.env == "production" or allow_external or is_local_host(settings.smtp_host):
        return
    raise MailNotAllowed(
        "Con ENV distinto de production solo se envía a un servidor SMTP local (Mailpit, localhost:1025). "
        "SMTP_HOST no es local: revisa apps/api/.env."
    )


class Outcome(StrEnum):
    TEMPORAL = "temporal"  # se reintenta en la siguiente ejecución (hasta ALERTS_MAX_ATTEMPTS)
    DETENER = "detener"  # autenticación, cuota diaria agotada o remitente rechazado: hace falta revisar la cuenta
    SERVIDOR = "servidor"  # conexión, TLS, 421: se detiene esta ejecución sin gastar intentos y se reintenta
    PERMANENTE = "permanente"  # rechazo del destinatario: el aviso queda fallido


@dataclass(frozen=True)
class SendFailure(Exception):
    outcome: Outcome
    code: str  # nunca el texto del servidor

    def __str__(self) -> str:
        return f"Error SMTP {self.outcome} (código {self.code})"


_EXTENDED = re.compile(rb"^\s*([245]\.\d{1,3}\.\d{1,3})\b")
AUTH_CODES = {530, 534, 535}
QUOTA_CODES = {"5.4.5"}  # Gmail: "Daily user sending quota exceeded" (llega con 550)


def _from_response(code: int, message: bytes | str | None) -> tuple[Outcome, str]:
    raw = message.encode("utf-8", "replace") if isinstance(message, str) else (message or b"")
    match = _EXTENDED.match(raw)
    extended = match.group(1).decode() if match else None
    shown = extended or str(code)
    if extended in QUOTA_CODES or code in AUTH_CODES:
        return Outcome.DETENER, shown
    if 400 <= code < 500:
        return Outcome.TEMPORAL, shown
    if 500 <= code < 600:
        return Outcome.PERMANENTE, shown
    return Outcome.TEMPORAL, shown


def classify(exc: BaseException) -> SendFailure:
    if isinstance(exc, SendFailure):
        return exc
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        # {dirección: (código, mensaje)}: la dirección no se usa.
        code, message = next(iter(exc.recipients.values()), (550, b""))
        return SendFailure(*_from_response(code, message))
    if isinstance(exc, smtplib.SMTPSenderRefused):  # MAIL_FROM rechazado: problema de la cuenta, no del destinatario
        outcome, code = _from_response(exc.smtp_code, exc.smtp_error)
        return SendFailure(Outcome.SERVIDOR if outcome == Outcome.TEMPORAL else Outcome.DETENER, code)
    if isinstance(exc, smtplib.SMTPResponseException):  # autenticación, datos y conexión
        outcome, code = _from_response(exc.smtp_code, exc.smtp_error)
        if exc.smtp_code == 421 or isinstance(exc, smtplib.SMTPConnectError):  # el servidor cierra o no atiende
            return SendFailure(Outcome.SERVIDOR, code)
        return SendFailure(outcome, code)
    if isinstance(exc, smtplib.SMTPNotSupportedError):
        return SendFailure(Outcome.DETENER, "no_soportado")  # p. ej. STARTTLS sin soporte: configuración
    if isinstance(exc, TimeoutError | socket.timeout):
        return SendFailure(Outcome.SERVIDOR, "tiempo")
    if isinstance(exc, ssl.SSLError):
        return SendFailure(Outcome.SERVIDOR, "tls")
    if isinstance(exc, smtplib.SMTPServerDisconnected | ConnectionError | OSError):
        return SendFailure(Outcome.SERVIDOR, "conexion")
    return SendFailure(Outcome.TEMPORAL, "error")


class SmtpSender:
    """Una conexión por ejecución, abierta al primer envío. Uso: `with SmtpSender(settings) as s: s.send(msg)`."""

    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self._conn: smtplib.SMTP | None = None

    def __enter__(self) -> "SmtpSender":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _connect(self) -> smtplib.SMTP:
        s = self._s
        context = ssl.create_default_context()
        if s.smtp_security == "ssl":
            conn = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=context)
        else:
            conn = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
            if s.smtp_security == "starttls":
                conn.starttls(context=context)
        if s.smtp_username and s.smtp_password is not None:
            conn.login(s.smtp_username, s.smtp_password.get_secret_value())
        return conn

    def send(self, msg: EmailMessage) -> None:
        """Lanza `SendFailure` (solo outcome y código) ante cualquier error; nunca el texto del servidor."""
        connecting = self._conn is None
        try:
            if connecting:
                self._conn = self._connect()
            self._conn.send_message(msg)
        except Exception as e:  # noqa: BLE001 — se reduce a un código; el original no se propaga (puede llevar datos)
            failure = classify(e)
            if connecting and failure.outcome in (Outcome.TEMPORAL, Outcome.PERMANENTE) and self._conn is None:
                # Falló al conectar (antes de cualquier destinatario): es del servidor, no de este correo.
                failure = SendFailure(Outcome.SERVIDOR, failure.code)
            self._drop()
            raise failure from None

    def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is None:
            return
        try:
            conn.quit()
        except Exception:  # noqa: BLE001 — cerrar nunca debe romper la ejecución
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

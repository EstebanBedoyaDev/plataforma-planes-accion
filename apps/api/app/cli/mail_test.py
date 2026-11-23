"""Correo de prueba de la configuración SMTP: `make mail-test TO=<dirección>` (python -m app.cli.mail_test).

Un solo correo, sin datos de la plataforma. No escribe la dirección en la salida ni en los logs. Fuera de producción
solo acepta un servidor local (Mailpit), salvo `--servidor-externo` (`make mail-test TO=… EXTERNO=1`), pensado para
probar la cuenta de Gmail antes del despliegue. De un error SMTP muestra solo el código.
"""

import argparse
import sys

from app.config import get_settings
from app.mail_templates import render_test
from app.mailer import MailNotAllowed, SendFailure, SmtpSender, ensure_allowed
from app.services.auth import EMAIL_RE, normalize_email


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Envía un correo de prueba de la configuración SMTP.")
    parser.add_argument("--para", required=True, help="dirección de destino")
    parser.add_argument(
        "--servidor-externo",
        action="store_true",
        help="en desarrollo, permite un servidor SMTP no local (p. ej. Gmail) solo para esta prueba",
    )
    args = parser.parse_args(argv)
    to = normalize_email(args.para or "")
    if not EMAIL_RE.match(to):
        print("Dirección de destino no válida (uso: make mail-test TO=persona@example.com).", file=sys.stderr)
        return 2
    settings = get_settings()
    try:
        ensure_allowed(settings, allow_external=args.servidor_externo)
    except MailNotAllowed as e:
        print(f"{e} Para una prueba puntual con un servidor externo: EXTERNO=1.", file=sys.stderr)
        return 2
    try:
        with SmtpSender(settings) as sender:
            sender.send(render_test(sender=settings.mail_from, to=to))
    except SendFailure as e:
        print(f"No se pudo enviar el correo de prueba: {e}.", file=sys.stderr)
        return 1
    print(f"Correo de prueba enviado por {settings.smtp_host}:{settings.smtp_port} ({settings.smtp_security}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Crea un usuario administrador desde consola: `make create-admin` (python -m app.cli.create_admin).

La contraseña se pide con getpass (no se muestra al escribir) y nunca se imprime ni se registra.
"""

import re
import sys
from getpass import getpass

from sqlalchemy.orm import Session, sessionmaker

from app.services.auth import EmailAlreadyExists, create_user, normalize_email

MIN_PASSWORD_LEN = 12
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _ask_email() -> str:
    while True:
        email = normalize_email(input("Correo: "))
        if EMAIL_RE.match(email):
            return email
        print("Correo no válido.")


def _ask_name() -> str:
    while True:
        name = input("Nombre completo: ").strip()
        if name:
            return name[:160]
        print("El nombre es obligatorio.")


def _ask_password() -> str:
    while True:
        password = getpass(f"Contraseña (mínimo {MIN_PASSWORD_LEN} caracteres): ")
        if len(password) < MIN_PASSWORD_LEN:
            print(f"La contraseña debe tener al menos {MIN_PASSWORD_LEN} caracteres.")
            continue
        if getpass("Repite la contraseña: ") != password:
            print("Las contraseñas no coinciden.")
            continue
        return password


def main(session_factory: sessionmaker[Session] | None = None) -> int:
    if session_factory is None:
        from app.db import SessionLocal

        session_factory = SessionLocal
    print("Crear usuario administrador")
    email = _ask_email()
    name = _ask_name()
    password = _ask_password()
    with session_factory() as db:
        try:
            user = create_user(db, email=email, full_name=name, password=password, global_role="admin", actor_id=None)
        except EmailAlreadyExists:
            print(f"Ya existe un usuario con el correo {email}.", file=sys.stderr)
            return 1
    print(f"Administrador creado (id {user.id}).")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.", file=sys.stderr)
        sys.exit(130)

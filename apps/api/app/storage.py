"""Almacenamiento de archivos subidos (docs/reglas-negocio.md §2.4): evidencias y originales del importador.

- Nombre en disco = UUID sin extensión, plano bajo `STORAGE_DIR` (carpeta 0700, archivos 0600). Nada que venga del
  cliente arma la ruta; `path_for` exige un UUID canónico y comprueba que la ruta resuelta queda dentro de la raíz.
- `stage` lee por trozos aplicando el tope mientras lee (no se fía de Content-Length), calcula sha256 y tamaño,
  escribe a un temporal (`.tmp/`), valida el tipo por contenido y renombra. Devuelve un `Staged`: usado como `with`,
  borra el archivo al salir salvo que se haya llamado a `keep()` después del commit. Orden archivo → BD: si la
  transacción falla se borra el archivo y nunca queda una fila sin archivo.
- Los logs llevan solo la clave (UUID), nunca el nombre original.
"""

from __future__ import annotations

import hashlib
import logging
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Protocol

from app.config import get_settings
from app.file_types import FileKind, UnsupportedFile, detect
from app.services.errors import Invalid, StorageUnavailable, TooLarge, UnsupportedType

logger = logging.getLogger("app.storage")

CHUNK = 64 * 1024
TMP = ".tmp"
EMPTY = "El archivo está vacío"


class Readable(Protocol):
    def read(self, n: int = -1, /) -> bytes: ...


def configured_dir() -> Path:
    """Raíz configurada (los tests la sustituyen por una carpeta en `tmp_path`)."""
    return get_settings().storage_path


def _private_dir(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def root() -> Path:
    return _private_dir(configured_dir()).resolve()


def path_for(key: str) -> Path:
    """Ruta de una clave. Solo un UUID canónico (minúsculas, con guiones) y siempre dentro de la raíz."""
    try:
        if str(uuid.UUID(key)) != key:
            raise ValueError
    except (ValueError, TypeError, AttributeError) as e:
        raise ValueError("Clave de almacenamiento no válida") from e
    base = root()
    path = (base / key).resolve()
    if path.parent != base:
        raise ValueError("Clave de almacenamiento no válida")
    return path


def too_large_message(max_bytes: int) -> str:
    return f"El archivo supera el máximo de {max_bytes // (1024 * 1024)} MB"


@dataclass
class Staged:
    key: str
    size: int
    sha256: str
    kind: FileKind
    _kept: bool = field(default=False, repr=False)

    def keep(self) -> None:
        """Llamar después del commit: el archivo ya tiene su fila."""
        self._kept = True

    def discard(self) -> None:
        if not self._kept:
            delete(self.key)

    def __enter__(self) -> Staged:
        return self

    def __exit__(self, *exc: object) -> None:
        self.discard()


def stage(
    src: Readable | BinaryIO, *, max_bytes: int, allowed: frozenset[FileKind], allow_active_content: bool = False
) -> Staged:
    """Guarda `src` como archivo nuevo (ver docstring del módulo). Errores: `Invalid` (vacío), `TooLarge`,
    `UnsupportedType`, `StorageUnavailable` (disco lleno, permisos). Ningún error deja temporal."""
    key = str(uuid.uuid4())
    try:
        tmp_dir = _private_dir(root() / TMP)
        tmp = tmp_dir / f"{key}.part"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as e:
        logger.error("No se pudo preparar el almacenamiento para %s: %s", key, e.strerror)
        raise StorageUnavailable from e
    try:
        digest, size = hashlib.sha256(), 0
        with os.fdopen(fd, "wb") as out:
            while chunk := src.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise TooLarge(too_large_message(max_bytes))
                digest.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if size == 0:
            raise Invalid(EMPTY)
        with open(tmp, "rb") as f:
            try:
                kind = detect(f, allowed, allow_active_content=allow_active_content)
            except UnsupportedFile as e:
                raise UnsupportedType(str(e)) from e
        final = path_for(key)
        os.replace(tmp, final)
        os.chmod(final, 0o600)
    except OSError as e:
        _remove(tmp)
        logger.error("No se pudo guardar el archivo %s: %s", key, e.strerror)
        raise StorageUnavailable from e
    except BaseException:
        _remove(tmp)
        raise
    return Staged(key=key, size=size, sha256=digest.hexdigest(), kind=kind)


def delete(key: str) -> None:
    """Borra el archivo de `key`; no falla si ya no existe. Un fallo deja un huérfano (nunca una fila sin archivo)."""
    try:
        path_for(key).unlink(missing_ok=True)
    except OSError as e:
        logger.warning("No se pudo borrar el archivo %s: %s", key, e.strerror)


def exists(key: str) -> bool:
    try:
        return path_for(key).is_file()
    except ValueError:
        return False


def _remove(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("No se pudo borrar el temporal %s", path.name)

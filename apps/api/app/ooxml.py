"""Defensas comunes para archivos OOXML (ZIP) subidos: importador y evidencias.

El tamaño descomprimido se toma de lo que declara el ZIP; `zipfile` no entrega más bytes de los declarados al leer
una parte, así que el tope vale aunque la cabecera mienta.
"""

import zipfile

MAX_UNZIPPED = 100 * 1024 * 1024  # suma descomprimida (openpyxl carga sharedStrings y estilos enteros)
MAX_ENTRIES = 10_000


class ZipTooLarge(ValueError):
    """Bomba zip: demasiado contenido descomprimido o demasiadas partes."""


def check_zip_bomb(zf: zipfile.ZipFile) -> None:
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNZIPPED:
        raise ZipTooLarge("El archivo descomprimido es demasiado grande")

"""Almacenamiento de archivos (docs/reglas-negocio.md §2.4). Siempre en `tmp_path` (fixture autouse de conftest)."""

import hashlib
import os
import stat
import uuid
from io import BytesIO
from pathlib import Path

import pytest

from app import storage
from app.file_types import EVIDENCE_KINDS, FileKind
from app.services.errors import Invalid, StorageUnavailable, TooLarge, UnsupportedType
from tests import file_builders as fb

MAX = 64 * 1024


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def test_tests_never_use_the_real_storage(tmp_path):
    assert storage.root().is_relative_to(tmp_path)


def test_stage_and_keep_writes_a_uuid_named_file_with_hash_and_size():
    data = fb.pdf()
    with storage.stage(BytesIO(data), max_bytes=MAX, allowed=EVIDENCE_KINDS) as staged:
        staged.keep()
    assert str(uuid.UUID(staged.key)) == staged.key
    assert staged.kind == FileKind.PDF
    assert staged.size == len(data)
    assert staged.sha256 == hashlib.sha256(data).hexdigest()
    path = storage.path_for(staged.key)
    assert path.read_bytes() == data
    assert path.parent == storage.root()
    assert _files(storage.root()) == [path]  # sin temporales


def test_permissions_are_private():
    with storage.stage(BytesIO(fb.png()), max_bytes=MAX, allowed=EVIDENCE_KINDS) as staged:
        staged.keep()
    assert stat.S_IMODE(storage.root().stat().st_mode) == 0o700
    assert stat.S_IMODE(storage.path_for(staged.key).stat().st_mode) == 0o600


def test_not_kept_is_deleted_when_the_block_ends():
    with storage.stage(BytesIO(fb.pdf()), max_bytes=MAX, allowed=EVIDENCE_KINDS) as staged:
        assert storage.path_for(staged.key).exists()
    assert _files(storage.root()) == []


def test_an_exception_inside_the_block_deletes_the_file():
    with pytest.raises(RuntimeError), storage.stage(BytesIO(fb.pdf()), max_bytes=MAX, allowed=EVIDENCE_KINDS):
        raise RuntimeError("la transacción falló")
    assert _files(storage.root()) == []


def test_empty_file_is_rejected():
    with pytest.raises(Invalid, match="vacío"):
        storage.stage(BytesIO(b""), max_bytes=MAX, allowed=EVIDENCE_KINDS)
    assert _files(storage.root()) == []


class Endless:
    """Un flujo que nunca termina: el tope debe cortarlo mientras se lee."""

    def __init__(self) -> None:
        self.read_bytes = 0

    def read(self, n: int = -1) -> bytes:
        chunk = b"%PDF-" if self.read_bytes == 0 else b"x" * max(n, 1)
        self.read_bytes += len(chunk)
        return chunk


def test_size_cap_is_applied_while_reading():
    src = Endless()
    with pytest.raises(TooLarge):
        storage.stage(src, max_bytes=MAX, allowed=EVIDENCE_KINDS)
    assert src.read_bytes <= MAX + storage.CHUNK + 5
    assert _files(storage.root()) == []


def test_exactly_the_cap_is_accepted_and_one_more_byte_is_not():
    data = fb.pdf()
    padded = data + b"\n" * (MAX - len(data))
    with storage.stage(BytesIO(padded), max_bytes=MAX, allowed=EVIDENCE_KINDS) as staged:
        assert staged.size == MAX
    with pytest.raises(TooLarge):
        storage.stage(BytesIO(padded + b"\n"), max_bytes=MAX, allowed=EVIDENCE_KINDS)


def test_unsupported_type_leaves_nothing():
    with pytest.raises(UnsupportedType):
        storage.stage(BytesIO(fb.HTML), max_bytes=MAX, allowed=EVIDENCE_KINDS)
    assert _files(storage.root()) == []


def test_write_failure_is_a_controlled_error_without_leftovers(monkeypatch, caplog):
    def broken_fsync(_fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", broken_fsync)
    with pytest.raises(StorageUnavailable) as e:
        storage.stage(BytesIO(fb.pdf()), max_bytes=MAX, allowed=EVIDENCE_KINDS)
    assert "No se pudo guardar el archivo" in e.value.mensaje
    assert _files(storage.root()) == []


@pytest.mark.parametrize(
    "key",
    ["../etc/passwd", "a" * 36, "", "..", str(uuid.uuid4()).upper(), str(uuid.uuid4()) + "/x", "/" + str(uuid.uuid4())],
)
def test_path_for_rejects_anything_but_a_canonical_uuid(key):
    with pytest.raises(ValueError):
        storage.path_for(key)


def test_delete_is_tolerant_and_only_touches_the_key():
    with storage.stage(BytesIO(fb.pdf()), max_bytes=MAX, allowed=EVIDENCE_KINDS) as staged:
        staged.keep()
    storage.delete(staged.key)
    storage.delete(staged.key)  # ya no existe: no falla
    assert not storage.path_for(staged.key).exists()

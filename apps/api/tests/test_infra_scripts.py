"""Funciones de infra/lib.sh ejecutadas como en los scripts (bash con `set -euo pipefail`).

Con pipefail, un `grep` sin coincidencias (sale con 1) o un `find` sobre una carpeta que no existe dentro de un
`$(…)` asignado termina el script EN SILENCIO. Pasó en producción: `restore.sh --prueba` con el almacenamiento aún
vacío no llegaba a "Prueba de restauración OK". Cada caso comprueba que el script sigue y llega al final.
"""

import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parents[3] / "infra" / "lib.sh"
END = "FIN-DEL-SCRIPT"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="hace falta bash")


def _run(body: str, **env: str) -> subprocess.CompletedProcess:
    script = f'set -euo pipefail\nsource "{LIB}"\n{body}\necho {END}\n'
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, timeout=30, env={"PATH": "/usr/bin:/bin", **env}
    )


def _tar(path: Path, files: list[str]) -> Path:
    """tar.gz como el de backup.sh (`tar -C /data/storage -cf - .`): entradas "./", "./<clave>"."""
    src = path / "storage"
    src.mkdir()
    for name in files:
        (src / name).write_bytes(b"x")
    out = path / "storage.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        tar.add(src, arcname=".")
    return out


def _keys(path: Path, keys: list[str]) -> Path:
    out = path / "keys.txt"
    out.write_text("".join(f"{k}\n" for k in keys))
    return out


@pytest.mark.parametrize(
    ("files", "keys", "expected"),
    [
        ([], [], "referenciados=0 en_respaldo=0 sin_archivo=0 sin_fila=0"),  # almacenamiento vacío (el bug)
        (["a"], [], "referenciados=0 en_respaldo=1 sin_archivo=0 sin_fila=1"),
        (["a", "b"], ["a", "b"], "referenciados=2 en_respaldo=2 sin_archivo=0 sin_fila=0"),
        (["a"], ["a", "c"], "referenciados=2 en_respaldo=1 sin_archivo=1 sin_fila=0"),
    ],
)
def test_storage_check(tmp_path, files, keys, expected):
    r = _run(f'storage_check "{_keys(tmp_path, keys)}" "{_tar(tmp_path, files)}"')
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [expected, END]


def test_env_get_missing_key_is_empty_not_a_silent_exit(tmp_path):
    env = tmp_path / ".env.prod"
    env.write_text('DOMAIN=planes-ejemplo.duckdns.org\nMAIL_FROM="Agroaceite en Acción <a@example.com>"\n')
    r = _run(
        f'ENV_FILE="{env}"\n'
        'a="$(env_get DOMAIN)"; b="$(env_get NO_EXISTE)"; c="$(env_get MAIL_FROM)"\n'
        'echo "[$a][$b][$c]"'
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["[planes-ejemplo.duckdns.org][][Agroaceite en Acción <a@example.com>]", END]


def test_latest_backup_without_backup_dir(tmp_path):
    r = _run('d="$(latest_backup)"; echo "[$d]"', PLANES_BACKUP_DIR=str(tmp_path / "no-existe"))
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["[]", END]


def test_latest_backup_picks_the_newest(tmp_path):
    for name in ("2026-11-27_083000Z", "2026-11-28_083000Z", "2026-11-28_101500Z_antes-de-abc1234"):
        (tmp_path / name).mkdir()
    r = _run("latest_backup", PLANES_BACKUP_DIR=str(tmp_path))
    assert r.stdout.splitlines() == [str(tmp_path / "2026-11-28_101500Z_antes-de-abc1234"), END]


def test_random_alnum(tmp_path):
    r = _run('a="$(random_alnum 64)"; b="$(random_alnum 32)"; echo "${#a} ${#b}"; [[ "$a$b" =~ ^[A-Za-z0-9]+$ ]]')
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["64 32", END]

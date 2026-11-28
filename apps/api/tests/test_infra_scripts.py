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
    ("files", "keys", "expected", "code"),
    [
        ([], [], "referenciados=0 en_respaldo=0 sin_archivo=0 sin_fila=0", 0),  # almacenamiento vacío (el bug)
        (["a"], [], "referenciados=0 en_respaldo=1 sin_archivo=0 sin_fila=1", 0),  # huérfano: solo se informa
        (["a", "b"], ["a", "b"], "referenciados=2 en_respaldo=2 sin_archivo=0 sin_fila=0", 0),
        (["a"], ["a", "c"], "referenciados=2 en_respaldo=1 sin_archivo=1 sin_fila=0", 1),  # falta un archivo
        ([], [f"k{i}" for i in range(10)], "referenciados=10 en_respaldo=0 sin_archivo=10 sin_fila=0", 1),
    ],
)
def test_storage_check(tmp_path, files, keys, expected, code):
    """La función decide (código de salida) y quien llama solo actúa: `if r="$(storage_check …)"`."""
    r = _run(
        f'if r="$(storage_check "{_keys(tmp_path, keys)}" "{_tar(tmp_path, files)}")"; then c=0; else c=$?; fi\n'
        'echo "$r"; echo "codigo=$c"'
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [expected, f"codigo={code}", END]


@pytest.mark.parametrize("tarball", ["no-existe.tar.gz", "corrupto.tar.gz"])
def test_storage_check_unreadable_tar_is_an_error_not_a_pass(tmp_path, tarball):
    (tmp_path / "corrupto.tar.gz").write_bytes(b"esto no es un tar")
    r = _run(
        f'if storage_check "{_keys(tmp_path, [])}" "{tmp_path / tarball}" >/dev/null 2>&1; then echo pasa; '
        'else echo "falla=$?"; fi'
    )
    assert r.stdout.splitlines() == ["falla=2", END]


def test_env_get_missing_key_is_empty_not_a_silent_exit(tmp_path):
    env = tmp_path / ".env.prod"
    env.write_text(
        'DOMAIN=planes-ejemplo.duckdns.org\nMAIL_FROM="Agroaceite en Acción <a@example.com>"\n'
        "DATABASE_URL=mysql+pymysql://u:p@mysql:3306/planes?charset=utf8mb4\n"
    )
    r = _run(
        f'ENV_FILE="{env}"\n'
        'a="$(env_get DOMAIN)"; b="$(env_get NO_EXISTE)"; c="$(env_get MAIL_FROM)"; d="$(env_get DATABASE_URL)"\n'
        'echo "[$a][$b][$c][$d]"'
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [
        "[planes-ejemplo.duckdns.org][][Agroaceite en Acción <a@example.com>]"
        "[mysql+pymysql://u:p@mysql:3306/planes?charset=utf8mb4]",  # el '=' de dentro se conserva
        END,
    ]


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


def test_random_alnum_failure_stops_an_assignment():
    """Si openssl falla, el script se detiene en la asignación (nunca un secreto vacío)."""
    r = _run('openssl() { return 1; }\nv="$(random_alnum 64)"\necho "no-debe-llegar[$v]"')
    assert r.returncode != 0
    assert "no-debe-llegar" not in r.stdout and END not in r.stdout
    assert "no se pudo generar" in r.stderr

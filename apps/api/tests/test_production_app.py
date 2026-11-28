"""Con ENV=production la API no expone la documentación interactiva (/docs, /redoc, /openapi.json).

La app se arma al importar app.main con la configuración del entorno: la variante de producción se prueba en un
subproceso aparte (variables ficticias válidas), sin tocar la app de los demás tests.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

API_DIR = Path(__file__).resolve().parents[1]
DOC_PATHS = ("/docs", "/redoc", "/openapi.json")

PROBE = """
import json
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
print(json.dumps({p: c.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json", "/api/v1/health")}))
"""


def _production_env(tmp_path: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SMTP_", "MAIL_", "DATABASE_", "PUBLIC_"))}
    env.update(
        ENV="production",
        SECRET_KEY="clave-ficticia-de-produccion-para-el-test-0123456789",
        DATABASE_URL="mysql+pymysql://usuario:ficticia@127.0.0.1:1/ninguna",
        PUBLIC_URL="https://planes-ejemplo.duckdns.org",
        STORAGE_DIR=str(tmp_path / "storage"),
        SMTP_HOST="smtp.example.com",
        SMTP_PORT="465",
        SMTP_SECURITY="ssl",
        SMTP_USERNAME="cuenta@example.com",
        SMTP_PASSWORD="ficticia",
        MAIL_FROM="Agroaceite en Acción <cuenta@example.com>",
        TRUSTED_PROXIES="172.31.250.10/32",
    )
    return env


def test_production_hides_interactive_docs(tmp_path):
    out = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=API_DIR,
        env=_production_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    codes = json.loads(out.stdout.strip().splitlines()[-1])
    assert {p: codes[p] for p in DOC_PATHS} == dict.fromkeys(DOC_PATHS, 404)
    assert codes["/api/v1/health"] == 200


def test_development_keeps_interactive_docs():
    client = TestClient(app)
    assert all(client.get(p).status_code == 200 for p in DOC_PATHS)

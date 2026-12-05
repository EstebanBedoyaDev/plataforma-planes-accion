"""Archivo original de la importación (docs/reglas-negocio.md §9): se guarda al confirmar, nunca en la vista previa;
lo descargan solo los coordinadores de planta y cada descarga queda en audit_log. Storage en `tmp_path`."""

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.importers.excel_plan import TEMPLATE_PATH
from app.main import app
from app.models import AuditLog, ImportBatch, Plan
from app.services import audit
from tests import factories as f
from tests import file_builders as fb
from tests.excel_builders import historic_xlsx

AS_OF = date(2026, 10, 11)
REAL = Path(__file__).parent / "fixtures" / "real"
ROWS = [
    (1, "Taller ficticio de primeros auxilios", "Certificado", None, "2026-10-01", "2026-10-05", None, "En Proceso"),
    (2, "Inspección de extintores", "Formato", None, "2026-10-01", "2026-10-20", None, "Sin Empezar"),
]
NAME = "Cronograma SSO Persona-Ficticia.xlsx"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def org(db, fixed_today):
    fixed_today(AS_OF)
    sso, rh = f.dept(db, "SSO"), f.dept(db, "RH")
    return {
        "sso": sso,
        "admin": f.user(db, "admin", {sso: "consulta"}),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


@pytest.fixture
def coord(org, login_as):
    return login_as(org["coord"])


def _stored(storage_dir) -> list[Path]:
    return sorted(p for p in storage_dir.glob("*") if p.is_file()) if storage_dir.exists() else []


def _preview(client, org, data, name=NAME):
    return client.post(
        "/api/v1/imports/preview", data={"departamento_id": str(org["sso"].id)}, files={"archivo": (name, data)}
    )


def _confirm(client, lote_id, data, name=NAME, **decisions):
    return client.post(
        f"/api/v1/imports/{lote_id}/confirm",
        data={"decisiones": json.dumps({"titulo": "Plan importado", "fecha_fin": "2027-01-22", **decisions})},
        files={"archivo": (name, data)},
    )


def _import(client, org, data=None) -> tuple[int, int]:
    data = data or historic_xlsx(ROWS, department="SSO")
    lote = _preview(client, org, data).json()["lote_id"]
    r = _confirm(client, lote, data)
    assert r.status_code == 201, r.text
    return lote, r.json()["plan_id"]


def _download(client, plan_id):
    return client.get(f"/api/v1/plans/{plan_id}/archivo-original")


def test_preview_never_stores_the_file(db, org, coord, storage_dir):
    body = _preview(coord, org, historic_xlsx(ROWS, department="SSO")).json()
    assert _stored(storage_dir) == []
    batch = db.get(ImportBatch, body["lote_id"])
    assert (batch.storage_key, batch.size_bytes, batch.mime_type) == (None, None, None)


def test_confirm_stores_the_original_as_is(db, org, coord, storage_dir):
    data = historic_xlsx(ROWS, department="SSO")
    lote, _ = _import(coord, org, data)
    db.expire_all()
    batch = db.get(ImportBatch, lote)
    (path,) = _stored(storage_dir)
    assert path.name == batch.storage_key
    assert path.read_bytes() == data
    assert batch.size_bytes == len(data)
    assert batch.sha256 == hashlib.sha256(data).hexdigest()
    assert batch.mime_type == XLSX_MIME


def test_xlsm_original_is_kept_as_xlsm(db, org, coord):
    data = fb.as_xlsm(historic_xlsx(ROWS, department="SSO"))
    lote = _preview(coord, org, data, name="sso.xlsm").json()["lote_id"]
    assert _confirm(coord, lote, data, name="sso.xlsm").status_code == 201
    db.expire_all()
    assert db.get(ImportBatch, lote).mime_type == "application/vnd.ms-excel.sheet.macroEnabled.12"


@pytest.mark.parametrize("who", ["coord", "coord2", "admin"])  # el admin, como un aprobador (2026-12-05)
def test_approvers_download_the_original(db, org, coord, login_as, who):
    data = historic_xlsx(ROWS, department="SSO")
    lote, plan_id = _import(coord, org, data)
    client = login_as(org[who])
    assert client.get(f"/api/v1/plans/{plan_id}").json()["archivo_original_descargable"] is True
    r = _download(client, plan_id)
    assert r.status_code == 200
    assert r.content == data
    assert r.headers["content-type"] == XLSX_MIME
    assert r.headers["content-disposition"].startswith("attachment;")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"
    rows = list(db.scalars(select(AuditLog).where(AuditLog.entity == "import_batch", AuditLog.event == "download")))
    assert [(x.entity_id, x.user_id, x.diff) for x in rows] == [(lote, org[who].id, {"plan_id": plan_id})]


@pytest.mark.parametrize(("who", "code"), [("gerencia", 403), ("jefe", 403), ("resp", 403)])
def test_nobody_else_downloads_the_original(db, org, coord, login_as, who, code):
    _, plan_id = _import(coord, org)
    client = login_as(org[who])
    assert client.get(f"/api/v1/plans/{plan_id}").json()["archivo_original_descargable"] is False
    assert _download(client, plan_id).status_code == code
    assert db.scalars(select(AuditLog).where(AuditLog.event == "download")).all() == []


def test_plan_outside_scope_is_404(db, org, coord, login_as):
    _, plan_id = _import(coord, org)
    assert _download(login_as(org["resp_rh"]), plan_id).status_code == 404
    assert _download(coord, 999_999).status_code == 404


def test_import_from_before_phase_5_has_no_file(db, org, coord):
    plan = f.plan(db, org["sso"])
    db.add(
        ImportBatch(
            file_name="antiguo.xlsx",
            sha256="0" * 64,
            department_id=org["sso"].id,
            plan_id=plan.id,
            profile="accion_evidencia",
            status="confirmado",
            report={},
            created_by=org["coord"].id,
        )
    )
    db.commit()
    assert coord.get(f"/api/v1/plans/{plan.id}").json()["archivo_original_descargable"] is False
    r = _download(coord, plan.id)
    assert r.status_code == 404
    assert r.json()["detail"] == "Este plan no tiene archivo original"


def test_plan_created_by_hand_has_no_file(db, org, coord):
    plan = f.plan(db, org["sso"])
    assert coord.get(f"/api/v1/plans/{plan.id}").json()["archivo_original_descargable"] is False
    assert _download(coord, plan.id).status_code == 404


def test_rejected_confirmations_leave_no_file(db, org, coord, storage_dir):
    data = historic_xlsx(ROWS, department="SSO")
    _import(coord, org, data)
    lote = _preview(coord, org, data).json()["lote_id"]
    assert _confirm(coord, lote, data).status_code == 409  # duplicado sin aceptar
    assert _confirm(coord, lote, historic_xlsx(ROWS[:1], department="SSO")).status_code == 409  # otro archivo
    assert len(_stored(storage_dir)) == 1


def test_failed_confirmation_deletes_the_file(db, org, coord, storage_dir, monkeypatch):
    data = historic_xlsx(ROWS, department="SSO")
    lote = _preview(coord, org, data).json()["lote_id"]
    real = audit.record

    def failing(db_, **kw):
        if kw["entity"] == "import_batch" and kw["event"] == "confirm":  # lo último antes del commit
            raise RuntimeError("fallo al confirmar")
        return real(db_, **kw)

    monkeypatch.setattr(audit, "record", failing)
    client = TestClient(app, raise_server_exceptions=False)
    client.cookies = coord.cookies
    assert _confirm(client, lote, data).status_code == 500
    assert _stored(storage_dir) == []
    db.expire_all()
    assert db.scalars(select(Plan)).all() == []


def test_audit_never_contains_the_file_name(db, org, coord, login_as):
    _, plan_id = _import(coord, org)
    _download(coord, plan_id)
    rows = db.scalars(select(AuditLog).where(AuditLog.entity == "import_batch")).all()
    assert {r.event for r in rows} >= {"preview", "confirm", "download"}
    dumped = json.dumps([r.diff for r in rows], ensure_ascii=False)
    assert "Persona-Ficticia" not in dumped
    (confirm,) = [r for r in rows if r.event == "confirm"]
    assert confirm.diff["size_bytes"] > 0 and len(confirm.diff["sha256"]) == 64


# ---------- la vista previa valida con el mismo detector ----------


@pytest.mark.parametrize(
    "data", [pytest.param(fb.docx(), id="word-renombrado"), pytest.param(fb.pdf(), id="pdf-renombrado")]
)
def test_preview_rejects_what_the_detector_rejects(db, org, coord, storage_dir, data):
    r = _preview(coord, org, data)
    assert r.status_code == 422
    assert "no es un Excel .xlsx válido" in r.json()["detail"]
    assert db.scalars(select(ImportBatch)).all() == []
    assert _stored(storage_dir) == []


def test_official_template_passes_preview_and_confirm(db, org, coord, storage_dir):
    data = TEMPLATE_PATH.read_bytes()
    body = _preview(coord, org, data, name="plantilla.xlsx").json()
    resp = [{"nombre": n, "usuario_id": None} for n in body["sin_resolver"]]
    r = _confirm(coord, body["lote_id"], data, name="plantilla.xlsx", responsables=resp, acepta_omitidas=True)
    assert r.status_code == 201, r.text
    assert len(_stored(storage_dir)) == 1


@pytest.mark.skipif(not (REAL / "SSO.xlsx").exists(), reason="sin fixtures reales")
@pytest.mark.parametrize("file", ["SSO", "RH"])
def test_real_files_pass_the_import_detector(file):
    from io import BytesIO

    from app.file_types import IMPORT_KINDS, detect

    detect(BytesIO((REAL / f"{file}.xlsx").read_bytes()), IMPORT_KINDS)


def test_importer_still_accepts_excel_with_embedded_objects_and_controls(db, org, coord, storage_dir):
    data = fb.xlsx_with_ole_and_activex(historic_xlsx(ROWS, department="SSO"))
    lote = _preview(coord, org, data).json()["lote_id"]
    assert _confirm(coord, lote, data).status_code == 201
    db.expire_all()
    batch = db.get(ImportBatch, lote)
    assert batch.mime_type == XLSX_MIME
    assert (storage_dir / batch.storage_key).read_bytes() == data

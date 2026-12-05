"""Evidencias (docs/reglas-negocio.md §2.4): subir, listar, descargar y retirar; flujo de revisión con archivos reales
(generados en código) y auditoría. El almacenamiento apunta a `tmp_path` (fixture autouse `storage_dir`)."""

import json
from io import BytesIO

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.domain.condition import Status
from app.models import Action, AuditLog, Evidence
from app.services import actions as actions_svc
from app.services import evidences as svc
from app.services.errors import Conflict
from tests import factories as f
from tests import file_builders as fb

# Flujo anterior (reglas-negocio §2.4): evidencias encendidas. El de cumplimiento directo: test_completion_api.py.
pytestmark = pytest.mark.usefixtures("evidences_on")


PDF = fb.pdf()
SECRET_NAME = "Licencia-maternidad-Persona-Ficticia.pdf"  # nombre distintivo: nunca debe llegar a audit_log


@pytest.fixture
def org(db):
    rh, sso = f.dept(db, "RH"), f.dept(db, "SSO")
    return {
        "rh": rh,
        "sso": sso,
        "plan": f.plan(db, sso),
        "admin": f.user(db, "admin"),
        "admin_sso": f.user(db, "admin", {sso: "jefe"}),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}),
        "consulta": f.user(db, memberships={sso: "consulta"}),
        "resp": f.user(db, memberships={sso: "responsable"}),
        "resp2": f.user(db, memberships={sso: "responsable"}),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


def _action(db, org, status=Status.PENDIENTE, responsible="resp", plan=None) -> Action:
    return f.action(db, org["sso"], org[responsible] if responsible else None, status, plan=plan or org["plan"])


def _upload(client, action_id, data=PDF, name="informe.pdf", mime="application/pdf"):
    return client.post(f"/api/v1/actions/{action_id}/evidencias", files={"archivo": (name, data, mime)})


def _svc_upload(db, user, action, data=PDF, name="informe.pdf") -> Evidence:
    return svc.upload(db, user, action.id, BytesIO(data), name)


def _move(db, user, action, target, comment=None):
    return actions_svc.transition(db, user, action.id, target, comment=comment, today=f.AS_OF)


def _stored(storage_dir) -> list:
    return sorted(p.name for p in storage_dir.glob("*") if p.is_file()) if storage_dir.exists() else []


def _audit(db, entity, event) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == entity, AuditLog.event == event)))


def _padded(i: int) -> bytes:
    """PDFs distintos (otro sha256)."""
    return PDF + f"% relleno {i}\n".encode()


# ---------- subir ----------


@pytest.mark.parametrize("status", [Status.PENDIENTE, Status.EN_PROGRESO])
def test_responsible_uploads_while_open(db, org, login_as, storage_dir, status):
    a = _action(db, org, status)
    r = _upload(login_as(org["resp"]), a.id, name=SECRET_NAME)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["id"] == a.id
    (ev,) = body["evidencias"]
    assert ev["estado_revision"] == "pendiente"
    assert ev["nombre_archivo"] == SECRET_NAME
    assert ev["tipo"] == "PDF"
    assert ev["tamano"] == len(PDF)
    assert ev["subida_por"]["id"] == org["resp"].id
    assert ev["descargable"] and ev["retirable"]
    row = db.get(Evidence, ev["id"])
    assert row.mime_type == "application/pdf"
    assert row.size_bytes == len(PDF)
    assert _stored(storage_dir) == [row.storage_key]
    assert (storage_dir / row.storage_key).read_bytes() == PDF


@pytest.mark.parametrize("status", [Status.EN_REVISION, Status.COMPLETADA, Status.CANCELADA])
def test_no_upload_in_review_or_closed(db, org, login_as, storage_dir, status):
    a = _action(db, org, status)
    r = _upload(login_as(org["resp"]), a.id)
    assert r.status_code == 409
    assert _stored(storage_dir) == []


@pytest.mark.parametrize("plan_status", ["borrador", "cerrado"])
def test_no_upload_outside_an_active_plan(db, org, login_as, storage_dir, plan_status):
    plan = f.plan(db, org["sso"], status=plan_status)
    a = _action(db, org, Status.EN_PROGRESO, plan=plan)
    assert _upload(login_as(org["resp"]), a.id).status_code == 409
    assert _stored(storage_dir) == []


@pytest.mark.parametrize(
    ("who", "code"),
    [
        ("coord", 403),
        ("jefe", 403),
        ("resp2", 403),
        ("consulta", 403),
        ("gerencia", 403),
        ("admin_sso", 403),
        ("resp_rh", 404),
        ("admin", 403),  # ve el plan como un aprobador (2026-12-05), pero nunca es responsable
    ],
)
def test_only_the_responsible_uploads(db, org, login_as, storage_dir, who, code):
    a = _action(db, org, Status.EN_PROGRESO)
    assert _upload(login_as(org[who]), a.id).status_code == code
    assert _stored(storage_dir) == []


def test_inactive_user_cannot_upload(db, org, login_as, storage_dir):
    a = _action(db, org, Status.EN_PROGRESO)
    client = login_as(org["resp"])
    org["resp"].active = False
    db.commit()
    assert _upload(client, a.id).status_code == 401
    assert _stored(storage_dir) == []


def test_unknown_action_is_404(db, org, login_as):
    assert _upload(login_as(org["resp"]), 999_999).status_code == 404


def test_coordinator_uploads_to_an_action_of_their_own(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO, responsible="coord")
    assert _upload(login_as(org["coord"]), a.id).status_code == 201


# ---------- validación ----------


@pytest.mark.parametrize(
    ("data", "name"),
    [
        pytest.param(fb.HTML, "informe.pdf", id="pdf-que-es-html"),
        pytest.param(fb.docx(vba=True), "acta.docx", id="docx-con-macros"),
        pytest.param(fb.zip_bomb(), "datos.xlsx", id="xlsx-bomba-zip"),
        pytest.param(fb.xlsm(), "datos.xlsx", id="xlsm-renombrado"),
        pytest.param(fb.OLE_DOC, "viejo.doc", id="doc-antiguo"),
        pytest.param(fb.SVG, "imagen.png", id="svg"),
        pytest.param(fb.plain_zip(), "paquete.zip", id="zip"),
        pytest.param(fb.EXE, "foto.jpg", id="ejecutable"),
    ],
)
def test_type_is_decided_by_content(db, org, login_as, storage_dir, data, name):
    a = _action(db, org, Status.EN_PROGRESO)
    r = _upload(login_as(org["resp"]), a.id, data=data, name=name, mime="application/pdf")
    assert r.status_code == 415
    detail = r.json()["detail"]  # genérico, o con la indicación de guardarlo como PDF si es contenido activo
    assert detail.startswith("Tipo de archivo no permitido") or detail.endswith("guárdalo como PDF y súbelo de nuevo")
    assert name not in r.text
    assert _stored(storage_dir) == []
    assert db.scalars(select(Evidence)).all() == []


def test_valid_content_with_a_wrong_extension_gets_the_real_one(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    r = _upload(login_as(org["resp"]), a.id, data=fb.png(), name="foto.pdf", mime="application/pdf")
    (ev,) = r.json()["evidencias"]
    assert ev["tipo"] == "PNG"
    assert ev["nombre_archivo"] == "foto.pdf.png"
    assert db.get(Evidence, ev["id"]).mime_type == "image/png"


def test_empty_file_is_rejected(db, org, login_as, storage_dir):
    a = _action(db, org, Status.EN_PROGRESO)
    r = _upload(login_as(org["resp"]), a.id, data=b"")
    assert r.status_code == 422
    assert "vacío" in r.json()["detail"]
    assert _stored(storage_dir) == []


def test_file_over_the_cap_is_rejected_while_reading(db, org, login_as, storage_dir, monkeypatch):
    monkeypatch.setattr(get_settings(), "evidence_max_mb", 1)
    a = _action(db, org, Status.EN_PROGRESO)
    big = PDF + b"\n" * (1024 * 1024)  # pasa el tope de la petición (1 MB + 512 KB) pero no el del archivo
    r = _upload(login_as(org["resp"]), a.id, data=big)
    assert r.status_code == 413
    assert r.json()["detail"] == "El archivo supera el máximo de 1 MB"
    assert _stored(storage_dir) == []


def test_upload_over_the_request_cap_is_rejected_before_reading_even_without_session(db, org):
    from fastapi.testclient import TestClient

    from app.main import app

    a = _action(db, org, Status.EN_PROGRESO)
    big = b"%PDF-" + b"x" * (11 * 1024 * 1024)
    r = _upload(TestClient(app), a.id, data=big)
    assert r.status_code == 413


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/informe.pdf", "informe.pdf"),
        ("C:\\fotos\\acta.pdf", "acta.pdf"),
        ("in\x07for\x1bme.pdf", "informe.pdf"),
        ("x" * 300 + ".pdf", "x" * 251 + ".pdf"),
    ],
)
def test_original_name_is_sanitized(db, org, raw, expected):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a, name=raw)
    assert ev.file_name == expected


def test_at_most_ten_pending_evidences(db, org, login_as, storage_dir):
    a = _action(db, org, Status.EN_PROGRESO)
    client = login_as(org["resp"])
    for i in range(10):
        assert _upload(client, a.id, data=_padded(i)).status_code == 201
    r = _upload(client, a.id, data=_padded(99))
    assert r.status_code == 409
    assert "10" in r.json()["detail"]
    assert len(_stored(storage_dir)) == 10


def test_the_same_file_twice_is_rejected_without_a_second_copy(db, org, login_as, storage_dir):
    a = _action(db, org, Status.EN_PROGRESO)
    client = login_as(org["resp"])
    assert _upload(client, a.id).status_code == 201
    r = _upload(client, a.id, name="otro-nombre.pdf")
    assert r.status_code == 409
    assert r.json()["detail"] == "Este archivo ya está adjunto a la acción"
    assert len(_stored(storage_dir)) == 1


def test_the_same_file_again_after_a_rejection_is_accepted(db, org):
    a = _action(db, org, Status.EN_PROGRESO)
    _svc_upload(db, org["resp"], a)
    _move(db, org["resp"], a, Status.EN_REVISION)
    _move(db, org["coord"], a, Status.EN_PROGRESO, "Falta la firma")
    assert _svc_upload(db, org["resp"], a).review_status == "pendiente"


def test_a_failed_commit_deletes_the_file(db, org, storage_dir, monkeypatch):
    a = _action(db, org, Status.EN_PROGRESO)

    def boom():
        raise RuntimeError("fallo de la BD")

    monkeypatch.setattr(db, "commit", boom)
    with pytest.raises(RuntimeError):
        _svc_upload(db, org["resp"], a)
    assert _stored(storage_dir) == []


def test_state_change_seen_under_lock_rejects_and_deletes_the_file(db, org, storage_dir, monkeypatch):
    """La acción pasó a revisión entre la comprobación temprana y el bloqueo: 409 y sin archivo."""
    a = _action(db, org, Status.EN_PROGRESO)
    _svc_upload(db, org["resp"], a, data=_padded(1))
    real_stage = svc.storage.stage

    def stage_then_submit(*args, **kwargs):
        staged = real_stage(*args, **kwargs)
        db.execute(Action.__table__.update().where(Action.id == a.id).values(status=Status.EN_REVISION.value))
        db.commit()
        return staged

    monkeypatch.setattr(svc.storage, "stage", stage_then_submit)
    with pytest.raises(Conflict):
        _svc_upload(db, org["resp"], a, data=_padded(2))
    assert len(_stored(storage_dir)) == 1


# ---------- listar y descargar ----------


@pytest.mark.parametrize("who", ["coord", "resp", "jefe", "coord2", "gerencia"])
def test_who_downloads(db, org, login_as, who):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a, name="acta firmada.pdf")
    r = login_as(org[who]).get(f"/api/v1/evidences/{ev.id}/descarga")
    assert r.status_code == 200
    assert r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment;")
    assert (
        "acta%20firmada.pdf" in r.headers["content-disposition"]
        or "acta firmada.pdf" in r.headers["content-disposition"]
    )
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_uploader_downloads_after_being_replaced_as_responsible(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    actions_svc.update(db, org["coord"], a.id, {"responsible_id": org["resp2"].id})
    assert login_as(org["resp"]).get(f"/api/v1/evidences/{ev.id}/descarga").status_code == 200


@pytest.mark.parametrize(
    ("who", "code"),
    [("consulta", 403), ("resp2", 403), ("resp_rh", 404)],
)
def test_who_does_not_download(db, org, login_as, who, code):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    assert login_as(org[who]).get(f"/api/v1/evidences/{ev.id}/descarga").status_code == code
    assert _audit(db, "evidence", "download") == []


@pytest.mark.parametrize("who", ["admin", "admin_sso"])
def test_admin_downloads_like_an_approver_and_it_is_audited(db, org, login_as, who):
    """Acceso total (decisión del cliente, 2026-12-05): ve y descarga las evidencias; la descarga queda en audit_log."""
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    assert login_as(org[who]).get(f"/api/v1/evidences/{ev.id}/descarga").status_code == 200
    [log] = _audit(db, "evidence", "download")
    assert log.user_id == org[who].id


@pytest.mark.parametrize("who", ["consulta"])
def test_viewers_see_count_date_and_state_but_not_the_file_name(db, org, login_as, who):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a, name=SECRET_NAME)
    _move(db, org["resp"], a, Status.EN_REVISION)
    _move(db, org["coord"], a, Status.EN_PROGRESO, "Falta la firma del médico")
    client = login_as(org[who])
    plan = client.get(f"/api/v1/plans/{org['plan'].id}").json()
    listed = client.get(f"/api/v1/actions/{a.id}/evidencias").json()
    for item in (next(x for x in plan["acciones"] if x["id"] == a.id)["evidencias"][0], listed[0]):
        assert item["id"] == ev.id
        assert item["estado_revision"] == "rechazada"
        assert item["subida_el"] and item["fecha_subida"]
        assert item["fecha_revision"] is None
        assert item["descargable"] is False and item["retirable"] is False
        for hidden in (
            "nombre_archivo",
            "tipo",
            "tamano",
            "subida_por",
            "revisada_por",
            "revisada_el",
            "comentario_revision",
        ):
            assert item[hidden] is None
    assert SECRET_NAME not in json.dumps(plan) + json.dumps(listed)
    assert "médico" not in json.dumps(plan) + json.dumps(listed)


def test_list_for_someone_who_cannot_see_the_plan_is_404(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    assert login_as(org["resp_rh"]).get(f"/api/v1/actions/{a.id}/evidencias").status_code == 404


@pytest.mark.parametrize("who", ["coord", "gerencia"])
def test_download_is_audited(db, org, login_as, who):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    login_as(org[who]).get(f"/api/v1/evidences/{ev.id}/descarga")
    (row,) = _audit(db, "evidence", "download")
    assert (row.entity_id, row.user_id) == (ev.id, org[who].id)
    assert row.diff == {"action_id": a.id}


def test_gerencia_sees_name_uploader_and_review_comment(db, org, login_as):
    """Gerencia abre las evidencias como el jefe (cliente, 2026-11-16): archivo, nombre, quién subió, comentario."""
    a = _action(db, org, Status.EN_PROGRESO)
    _svc_upload(db, org["resp"], a, name="acta firmada.pdf")
    _move(db, org["resp"], a, Status.EN_REVISION)
    _move(db, org["coord"], a, Status.EN_PROGRESO, "Falta la firma")
    (item,) = login_as(org["gerencia"]).get(f"/api/v1/actions/{a.id}/evidencias").json()
    assert item["descargable"] is True and item["retirable"] is False
    assert item["nombre_archivo"] == "acta firmada.pdf"
    assert item["subida_por"]["id"] == org["resp"].id
    assert item["comentario_revision"] == "Falta la firma"


def test_evidence_without_a_file_on_disk_is_404_not_500(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = f.evidence(db, a, org["resp"])  # fila sin archivo (datos de antes de la fase 5)
    r = login_as(org["coord"]).get(f"/api/v1/evidences/{ev.id}/descarga")
    assert r.status_code == 404
    assert r.json()["detail"] == "El archivo de la evidencia no está disponible"
    assert _audit(db, "evidence", "download") == []


# ---------- retirar ----------


def test_uploader_withdraws_a_pending_evidence(db, org, login_as, storage_dir):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    ev_id, key = ev.id, ev.storage_key
    r = login_as(org["resp"]).delete(f"/api/v1/evidences/{ev_id}")
    assert r.status_code == 200
    assert r.json()["evidencias"] == []
    db.expire_all()
    assert db.get(Evidence, ev_id) is None
    assert _stored(storage_dir) == []
    (row,) = _audit(db, "evidence", "withdraw")
    assert row.entity_id == ev_id
    assert row.diff["sha256"] and row.diff["action_id"] == a.id
    assert key not in json.dumps(row.diff)


@pytest.mark.parametrize(("who", "code"), [("coord", 403), ("jefe", 403), ("resp2", 403), ("resp_rh", 404)])
def test_only_the_uploader_withdraws(db, org, login_as, storage_dir, who, code):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    assert login_as(org[who]).delete(f"/api/v1/evidences/{ev.id}").status_code == code
    assert len(_stored(storage_dir)) == 1


def test_no_withdraw_in_review(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    _move(db, org["resp"], a, Status.EN_REVISION)
    assert login_as(org["resp"]).delete(f"/api/v1/evidences/{ev.id}").status_code == 409


@pytest.mark.parametrize("outcome", ["aprobada", "rechazada"])
def test_a_reviewed_evidence_is_never_deleted(db, org, login_as, storage_dir, outcome):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    _move(db, org["resp"], a, Status.EN_REVISION)
    if outcome == "aprobada":
        _move(db, org["coord"], a, Status.COMPLETADA)
    else:
        _move(db, org["coord"], a, Status.EN_PROGRESO, "Ilegible")
    r = login_as(org["resp"]).delete(f"/api/v1/evidences/{ev.id}")
    assert r.status_code == 409
    assert len(_stored(storage_dir)) == 1


# ---------- flujo con evidencias reales ----------


def test_full_flow_submit_and_approve(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    resp = login_as(org["resp"])
    before = resp.get(f"/api/v1/plans/{org['plan'].id}").json()
    caps = next(x for x in before["acciones"] if x["id"] == a.id)
    assert caps["evidencia_subible"] is True
    assert "en_revision" not in [t["destino"] for t in caps["transiciones_disponibles"]]
    assert resp.post(f"/api/v1/actions/{a.id}/transicion", json={"destino": "en_revision"}).status_code == 422

    body = _upload(resp, a.id).json()
    assert "en_revision" in [t["destino"] for t in body["transiciones_disponibles"]]
    r = resp.post(f"/api/v1/actions/{a.id}/transicion", json={"destino": "en_revision"})
    assert r.status_code == 200
    assert r.json()["evidencia_subible"] is False
    assert r.json()["evidencias"][0]["retirable"] is False

    r = login_as(org["coord"]).post(f"/api/v1/actions/{a.id}/transicion", json={"destino": "completada"})
    assert r.status_code == 200
    assert r.json()["evidencias"][0]["estado_revision"] == "aprobada"
    assert r.json()["evidencias"][0]["revisada_por"]["id"] == org["coord"].id


def test_reject_marks_rejected_with_the_comment(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    _svc_upload(db, org["resp"], a)
    _move(db, org["resp"], a, Status.EN_REVISION)
    r = login_as(org["coord"]).post(
        f"/api/v1/actions/{a.id}/transicion", json={"destino": "en_progreso", "comentario": "Falta la firma"}
    )
    (ev,) = r.json()["evidencias"]
    assert (ev["estado_revision"], ev["comentario_revision"]) == ("rechazada", "Falta la firma")


def test_cancel_marks_pending_evidence_rejected(db, org):
    a = _action(db, org, Status.EN_PROGRESO)
    ev = _svc_upload(db, org["resp"], a)
    _move(db, org["coord"], a, Status.CANCELADA, "Ya no aplica")
    db.refresh(ev)
    assert ev.review_status == "rechazada"
    assert ev.review_comment == "Acción cancelada: Ya no aplica"


def test_whoever_uploaded_does_not_approve_or_reject(db, org, login_as):
    """coord fue responsable y subió evidencia; luego la acción pasó a resp. coord ya no la aprueba ni rechaza."""
    a = _action(db, org, Status.EN_PROGRESO, responsible="coord")
    _svc_upload(db, org["coord"], a, data=_padded(1))
    _move(db, org["coord"], a, Status.EN_REVISION)
    _move(db, org["coord2"], a, Status.EN_PROGRESO, "Incompleta")
    actions_svc.update(db, org["coord2"], a.id, {"responsible_id": org["resp"].id})
    _svc_upload(db, org["resp"], a, data=_padded(2))
    _move(db, org["resp"], a, Status.EN_REVISION)

    coord = login_as(org["coord"])
    detail = coord.get(f"/api/v1/plans/{org['plan'].id}").json()
    assert next(x for x in detail["acciones"] if x["id"] == a.id)["transiciones_disponibles"] == []
    for body in ({"destino": "completada"}, {"destino": "en_progreso", "comentario": "No"}):
        assert coord.post(f"/api/v1/actions/{a.id}/transicion", json=body).status_code == 403
    r = login_as(org["coord2"]).post(f"/api/v1/actions/{a.id}/transicion", json={"destino": "completada"})
    assert r.status_code == 200


def test_capabilities_by_actor(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    _svc_upload(db, org["resp"], a)
    for who, subible, descargable, retirable in (
        ("resp", True, True, True),
        ("coord", False, True, False),
        ("jefe", False, True, False),
        ("gerencia", False, True, False),  # abre las evidencias (cliente, 2026-11-16)
    ):
        detail = login_as(org[who]).get(f"/api/v1/plans/{org['plan'].id}").json()
        item = next(x for x in detail["acciones"] if x["id"] == a.id)
        assert item["evidencia_subible"] is subible, who
        assert (item["evidencias"][0]["descargable"], item["evidencias"][0]["retirable"]) == (descargable, retirable)


# ---------- auditoría ----------


def test_audit_log_never_contains_the_file_name(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    resp = login_as(org["resp"])
    first = _upload(resp, a.id, data=_padded(1), name=SECRET_NAME).json()["evidencias"][0]
    _upload(resp, a.id, data=_padded(2), name=SECRET_NAME)
    resp.delete(f"/api/v1/evidences/{first['id']}")
    second = db.scalars(select(Evidence)).one()
    login_as(org["coord"]).get(f"/api/v1/evidences/{second.id}/descarga")
    _move(db, org["resp"], a, Status.EN_REVISION)
    _move(db, org["coord"], a, Status.COMPLETADA)

    rows = db.scalars(select(AuditLog)).all()
    assert {(r.entity, r.event) for r in rows} >= {
        ("evidence", "create"),
        ("evidence", "withdraw"),
        ("evidence", "download"),
        ("evidence", "review"),
    }
    dumped = json.dumps([r.diff for r in rows], ensure_ascii=False)
    assert SECRET_NAME not in dumped
    assert "maternidad" not in dumped.lower()
    (create,) = [r for r in rows if r.event == "create" and r.entity_id == second.id]
    assert create.diff == {
        "action_id": a.id,
        "mime_type": "application/pdf",
        "size_bytes": second.size_bytes,
        "sha256": second.sha256,
    }


# ---------- límites para la interfaz ----------


def test_limits_come_from_the_api(db, org, login_as):
    r = login_as(org["resp"]).get("/api/v1/evidences/limites")
    assert r.status_code == 200
    body = r.json()
    assert body["max_mb"] == 10
    assert body["max_pendientes"] == 10
    assert {t["tipo"] for t in body["tipos"]} == {"PDF", "JPG", "PNG", "Word", "Excel"}
    for ext in (".pdf", ".jpg", ".jpeg", ".png", ".docx", ".xlsx"):
        assert ext in body["accept"]


# ---------- tope general del cuerpo de la petición ----------


def test_any_body_over_one_mb_is_rejected(db, org, login_as):
    client = login_as(org["resp"])
    r = client.post("/api/v1/auth/login", content=b"x" * (1024 * 1024 + 1), headers={"Content-Type": "text/plain"})
    assert r.status_code == 413


def test_body_without_content_length_is_rejected(db, org, login_as):
    client = login_as(org["resp"])

    def chunks():
        yield b'{"email": "persona@example.com", '
        yield b'"password": "no-importa-123"}'

    r = client.post("/api/v1/auth/login", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 411


def test_small_bodies_and_empty_posts_still_work(db, org, login_as):
    a = _action(db, org, Status.PENDIENTE)
    client = login_as(org["resp"])
    assert client.post(f"/api/v1/actions/{a.id}/transicion", json={"destino": "en_progreso"}).status_code == 200
    assert client.post("/api/v1/auth/logout").status_code in (200, 204)


def test_word_with_embedded_object_is_rejected_with_the_pdf_hint(db, org, login_as, storage_dir):
    a = _action(db, org, Status.EN_PROGRESO)
    r = _upload(
        login_as(org["resp"]), a.id, data=fb.docx(extra_part="word/embeddings/oleObject1.bin"), name="acta.docx"
    )
    assert r.status_code == 415
    assert "guárdalo como PDF y súbelo de nuevo" in r.json()["detail"]
    assert _stored(storage_dir) == []


def test_word_with_a_chart_is_accepted(db, org, login_as):
    a = _action(db, org, Status.EN_PROGRESO)
    assert _upload(login_as(org["resp"]), a.id, data=fb.docx_with_chart(), name="informe.docx").status_code == 201

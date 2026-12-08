"""Exportación de contratistas para auditoría (2026-12-08, reglas-negocio §11.11). Datos ficticios (@example.com)."""

import io
import zipfile
from datetime import UTC, date, datetime, timedelta

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.cli import fake_files
from app.domain import contractor_export as ex
from app.domain import contractor_questionnaire as q
from app.domain import permissions as p
from app.models import ContractorContract, ContractorSubmission
from tests import factories as f
from tests.test_contractor_answers_api import BASE, FICHA, _answer, _audit, _flagged, _req, _upload
from tests.test_contractors_api import _contract

TODAY = date(2026, 12, 8)
COMPANY = "Empresa Exportable 7720"
SECRET_NAME = "nombre-original-secreto.pdf"


@pytest.fixture
def org(db, fixed_today):
    fixed_today(TODAY)
    return {
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "gestora": _flagged(db, f.user(db, "usuario"), manager=True),
        "rev_legal": _flagged(
            db, f.user(db, "usuario", name="Revisora Legal Ficticia"), reviewer=True, topics=("legal",)
        ),
        "rev_sso": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("sso",)),
        "plain": f.user(db, "usuario"),
    }


def _setup(login_as, org) -> int:
    g = login_as(org["gestora"])
    body = {
        "nombre": COMPANY,
        "categorias": ["transporte_fruta"],
        "contacto": "Contacto Privado",
        "telefono": "55551234",
        "correo": "privado@example.com",
        **FICHA,
    }
    cid = g.post(BASE, json=body).json()["id"]
    # Legal: «Sí» con documento aceptado; SSO: «No» con compromiso aceptado
    r = g.post(
        f"{BASE}/{cid}/requisitos/legal.patente/archivos",
        files={"archivo": (SECRET_NAME, fake_files.pdf("Patente exportable"), "application/pdf")},
    )
    assert r.status_code in (200, 201), r.text
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    assert login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 200
    sso_key = next(r.key for r in q.TEMPLATE.requirements if r.topic.value == "sso" and r.key != "sso.plan_prevencion")
    assert _answer(g, cid, sso_key, "no", compromiso=(TODAY + timedelta(days=20)).isoformat()).status_code == 200
    sid = _req(g.get(f"{BASE}/{cid}").json(), sso_key)["envio"]["id"]
    assert login_as(org["rev_sso"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 200
    assert _contract(g, cid, fin="2027-06-30").status_code == 201
    return cid


# ---------- dominio puro ----------


def test_formula_injection_is_neutralized():
    for v in ("=HYPERLINK(1)", "+1", "-1", "@SUM", "\tx"):
        assert ex.safe(v) == "'" + v
    assert ex.safe("Empresa") == "Empresa" and ex.safe(5) == 5


def test_codes_and_slugs():
    codes = ex.codes(q.TEMPLATE)
    first = q.TEMPLATE.requirements[0]
    assert codes[first.key] == f"S{first.section}-01"
    assert len(set(codes.values())) == len(q.TEMPLATE.requirements)
    assert ex.slug("Patente de comercio / NIT ñ") == "Patente-de-comercio-NIT-n"
    assert ex.slug("¿?") == "requisito"


@pytest.mark.parametrize(
    "applies,review,answer,commitment,expiry,text",
    [
        (q.Applies.NO, None, None, None, None, "No aplica"),
        (q.Applies.UNKNOWN, None, None, None, None, "Falta un dato de la ficha"),
        (q.Applies.YES, None, None, None, None, "Falta"),
        (q.Applies.YES, q.Review.ACEPTADO, q.Answer.SI, None, None, "Aceptado"),
        (q.Applies.YES, q.Review.ACEPTADO, q.Answer.SI, None, q.Expiry.VENCIDO, "Vencido"),
        (q.Applies.YES, q.Review.ACEPTADO, q.Answer.NO, date(2027, 1, 5), None, "No · 05/01/2027"),
        (q.Applies.YES, q.Review.ACEPTADO, q.Answer.NA, None, None, "N/A"),
        (q.Applies.YES, q.Review.POR_REVISAR, q.Answer.SI, None, None, "Por revisar"),
        (q.Applies.YES, q.Review.REABIERTA, q.Answer.SI, None, None, "Reabierto"),
        (q.Applies.YES, q.Review.RECHAZADO, q.Answer.SI, None, None, "Rechazado"),
    ],
)
def test_requirement_cell(applies, review, answer, commitment, expiry, text):
    assert ex.requirement_cell(applies, review, answer, commitment, expiry) == text


# ---------- permisos ----------


@pytest.mark.parametrize(
    "who,code",
    [
        ("coord", 200),
        ("admin", 200),
        ("gestora", 200),
        ("rev_legal", 200),
        ("rev_sso", 403),
        ("gerencia", 403),
        ("plain", 403),
    ],
)
def test_who_exports_the_excel(db, org, login_as, who, code):
    assert login_as(org[who]).get(f"{BASE}/exportar").status_code == code


def test_me_flag(db, org, login_as):
    assert login_as(org["rev_legal"]).get("/api/v1/auth/me").json()["permisos"]["exportar_contratistas"] is True
    assert login_as(org["rev_sso"]).get("/api/v1/auth/me").json()["permisos"]["exportar_contratistas"] is False


# ---------- Excel ----------


def test_excel_columns_states_and_no_personal_data(db, org, login_as, storage_dir):
    _setup(login_as, org)
    g = login_as(org["gestora"])
    g.post(BASE, json={"nombre": '=HYPERLINK("http://x")', "categorias": ["riego"], **FICHA})
    r = login_as(org["coord"]).get(f"{BASE}/exportar")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(ex_xlsx())
    assert "attachment" in r.headers["content-disposition"] and "2026-12-08" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    ws = load_workbook(io.BytesIO(r.content)).active
    rows = list(ws.iter_rows(values_only=True))
    header = rows[0]
    assert header[:9] == (
        "Empresa",
        "Categorías",
        "Activo",
        "Estado",
        "Avance",
        "Contrato vigente",
        "Fin del contrato",
        "Contrato",
        "Compromisos abiertos",
    )
    assert len(header) == 9 + len(q.TEMPLATE.requirements)
    by_name = {row[0]: row for row in rows[1:]}
    row = by_name[COMPANY]
    assert row[2] == "Sí" and row[5] == "C-001" and row[6] == "30/06/2027" and row[7] == "Vigente"
    assert row[8] == 1  # el «No» aceptado de SSO (nace «Sin responsable»)
    codes = ex.codes(q.TEMPLATE)
    col = {h: i for i, h in enumerate(header)}
    patente = q.TEMPLATE.by_key["legal.patente"]
    assert row[col[ex.header(patente, codes["legal.patente"])]] == "Aceptado"
    assert any(str(v).startswith("No · ") for v in row[9:])
    # Fórmula neutralizada
    assert '\'=HYPERLINK("http://x")' in by_name
    # Sin datos personales de contacto
    text = " ".join(str(v) for row in rows for v in row if v is not None)
    for secret in ("Contacto Privado", "55551234", "privado@example.com", FICHA["nit"], FICHA["representante_legal"]):
        assert secret not in text
    (log,) = _audit(db, "contractor", "export")
    assert log.user_id == org["coord"].id and log.diff == {"contratistas": 2, "formato": "xlsx"}


def ex_xlsx() -> str:
    return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ---------- expediente ----------


def _zip(resp) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(resp.content))


def test_dossier_for_a_manager_has_documents_contract_and_summary(db, org, login_as, storage_dir):
    cid = _setup(login_as, org)
    # Revisado a las 03:00 UTC del 9: en la planta (UTC−6) todavía es el 8
    s = db.scalars(select(ContractorSubmission).where(ContractorSubmission.requirement_key == "legal.patente")).one()
    s.reviewed_at = datetime(2026, 12, 9, 3, 0, tzinfo=UTC).replace(tzinfo=None)
    db.commit()
    r = login_as(org["gestora"]).get(f"{BASE}/{cid}/expediente")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    assert f"expediente-contratista-{cid}.zip" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "no-store"
    z = _zip(r)
    names = z.namelist()
    code = ex.codes(q.TEMPLATE)["legal.patente"]
    assert f"{code}_Patente-de-comercio/01.pdf" in names
    assert "contrato/01.pdf" in names and "resumen.xlsx" in names
    assert not any(SECRET_NAME in n or COMPANY in n for n in names)
    assert len(names) == 3  # el «No» no tiene archivos
    summary = list(load_workbook(io.BytesIO(z.read("resumen.xlsx"))).active.values)
    assert summary[0][:6] == ("Código", "Requisito", "Tema", "Estado", "Respuesta", "Revisor")
    patente = next(row for row in summary if row[0] == code)
    assert patente[3] == "Aceptado" and patente[4] == "Sí" and patente[5] == "Revisora Legal Ficticia"
    assert patente[6] == "08/12/2026" and patente[9] == 1
    assert any(row[7] for row in summary[1:])  # fecha de compromiso del «No»
    (log,) = _audit(db, "contractor", "export_dossier")
    assert log.entity_id == cid and log.diff == {"archivos": 2, "contrato": True}
    assert SECRET_NAME not in str(log.diff)


def test_dossier_of_a_sso_reviewer_only_has_sso_documents(db, org, login_as, storage_dir):
    cid = _setup(login_as, org)
    r = login_as(org["rev_sso"]).get(f"{BASE}/{cid}/expediente")
    assert r.status_code == 200
    names = _zip(r).namelist()
    assert names == ["resumen.xlsx"]  # ni la patente (Legal) ni el contrato
    (log,) = _audit(db, "contractor", "export_dossier")
    assert log.diff == {"archivos": 0, "contrato": False}


def test_dossier_of_a_legal_reviewer_has_legal_and_contract(db, org, login_as, storage_dir):
    cid = _setup(login_as, org)
    names = _zip(login_as(org["rev_legal"]).get(f"{BASE}/{cid}/expediente")).namelist()
    assert "contrato/01.pdf" in names and any(n.endswith("Patente-de-comercio/01.pdf") for n in names)


@pytest.mark.parametrize("who,code", [("gerencia", 404), ("plain", 404)])
def test_dossier_outside_the_module(db, org, login_as, storage_dir, who, code):
    cid = _setup(login_as, org)
    assert login_as(org[who]).get(f"{BASE}/{cid}/expediente").status_code == code
    assert login_as(org["coord"]).get(f"{BASE}/999999/expediente").status_code == 404


def test_reviewer_without_topics_cannot_download_a_dossier(db, org, login_as, storage_dir):
    cid = _setup(login_as, org)
    lonely = _flagged(db, f.user(db, "usuario"), reviewer=True)
    assert login_as(lonely).get(f"{BASE}/{cid}/expediente").status_code == 403
    assert _audit(db, "contractor", "export_dossier") == []


def test_dossier_temp_file_is_removed(db, org, login_as, storage_dir, monkeypatch):
    import tempfile
    from pathlib import Path

    made: list[str] = []
    real = tempfile.mkstemp

    def spy(*a, **kw):
        fd, path = real(*a, **kw)
        made.append(path)
        return fd, path

    monkeypatch.setattr(tempfile, "mkstemp", spy)
    cid = _setup(login_as, org)
    assert login_as(org["coord"]).get(f"{BASE}/{cid}/expediente").status_code == 200
    assert len(made) == 1 and not Path(made[0]).exists()


def test_export_permission_matches_contracts():
    from app.domain.contractors import Topic

    def actor(**kw):
        return p.Actor(p.GlobalRole.USUARIO, **kw)

    assert p.can_export_contractors(actor(contractor_manager=True))
    assert p.can_export_contractors(actor(contractor_reviewer=True, reviewer_topics=frozenset({Topic.LEGAL})))
    assert not p.can_export_contractors(actor(contractor_reviewer=True, reviewer_topics=frozenset({Topic.SSO})))
    assert not p.can_export_contractors(actor())


def test_detail_flag_for_the_dossier_button(db, org, login_as, storage_dir):
    cid = _setup(login_as, org)
    lonely = _flagged(db, f.user(db, "usuario"), reviewer=True)
    for who, expected in (("gestora", True), ("rev_sso", True), ("rev_legal", True), ("coord", True)):
        assert login_as(org[who]).get(f"{BASE}/{cid}").json()["expediente_descargable"] is expected
    assert login_as(lonely).get(f"{BASE}/{cid}").json()["expediente_descargable"] is False


# ---------- lo que el expediente no incluye ----------


def _names(login_as, org, cid) -> list[str]:
    return _zip(login_as(org["coord"]).get(f"{BASE}/{cid}/expediente")).namelist()


def _patente_dir() -> str:
    return f"{ex.codes(q.TEMPLATE)['legal.patente']}_Patente-de-comercio/"


def test_pending_rejected_and_reopened_files_are_not_in_the_dossier(db, org, login_as, storage_dir):
    g = login_as(org["gestora"])
    cid = g.post(BASE, json={"nombre": COMPANY, "categorias": ["riego"], **FICHA}).json()["id"]
    _upload(g, cid, "legal.patente", fake_files.pdf("Por revisar"))
    assert not any(n.startswith(_patente_dir()) for n in _names(login_as, org, cid))  # por revisar
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/rechazar", json={"motivo": "Ilegible"})
    assert not any(n.startswith(_patente_dir()) for n in _names(login_as, org, cid))  # rechazado
    _upload(g, cid, "legal.patente", fake_files.pdf("Segunda"))
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar")
    assert [n for n in _names(login_as, org, cid) if n.startswith(_patente_dir())] == [_patente_dir() + "01.pdf"]
    r = login_as(org["coord"]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "Revisar otra vez"})
    assert r.status_code == 200, r.text
    assert not any(n.startswith(_patente_dir()) for n in _names(login_as, org, cid))  # reabierto


def test_a_requirement_that_stopped_applying_is_left_out(db, org, login_as, storage_dir):
    g = login_as(org["gestora"])
    cid = g.post(BASE, json={"nombre": COMPANY, "categorias": ["riego"], **FICHA}).json()["id"]
    _upload(g, cid, "sso.plan_prevencion", fake_files.pdf("Plan"))
    sid = _req(g.get(f"{BASE}/{cid}").json(), "sso.plan_prevencion")["envio"]["id"]
    assert login_as(org["rev_sso"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 200
    code = ex.codes(q.TEMPLATE)["sso.plan_prevencion"]
    assert any(n.startswith(code) for n in _names(login_as, org, cid))
    assert g.patch(f"{BASE}/{cid}", json={"trabajadores_asignados": 15}).status_code == 200
    assert not any(n.startswith(code) for n in _names(login_as, org, cid))


def test_missing_contract_file_is_skipped(db, org, login_as, storage_dir):
    from app import storage

    cid = _setup(login_as, org)
    k = db.scalars(select(ContractorContract).where(ContractorContract.contractor_id == cid)).one()
    storage.delete(k.storage_key)
    names = _names(login_as, org, cid)
    assert "contrato/01.pdf" not in names
    (log,) = _audit(db, "contractor", "export_dossier")
    assert log.diff["contrato"] is False


# ---------- bordes de fechas en el Excel ----------


def _row(login_as, org, name):
    rows = list(load_workbook(io.BytesIO(login_as(org["coord"]).get(f"{BASE}/exportar").content)).active.values)
    col = {h: i for i, h in enumerate(rows[0])}
    return next(r for r in rows[1:] if r[0] == name), col


@pytest.mark.parametrize("end,label", [(TODAY, "Vigente"), (TODAY - timedelta(days=1), "Vencido")])
def test_contract_ending_today_is_still_valid(db, org, login_as, storage_dir, end, label):
    g = login_as(org["gestora"])
    cid = g.post(BASE, json={"nombre": COMPANY, "categorias": ["riego"], **FICHA}).json()["id"]
    assert _contract(g, cid, inicio="2026-01-01", fin=end.isoformat()).status_code == 201
    row, col = _row(login_as, org, COMPANY)
    assert row[col["Contrato"]] == label


@pytest.mark.parametrize("expires,label", [(TODAY, "Aceptado"), (TODAY - timedelta(days=1), "Vencido")])
def test_document_expiring_today_is_still_accepted(db, org, login_as, storage_dir, expires, label):
    g = login_as(org["gestora"])
    cid = g.post(BASE, json={"nombre": COMPANY, "categorias": ["riego"], **FICHA}).json()["id"]
    _upload(g, cid, "legal.patente", fake_files.pdf("Con vencimiento"))
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    assert login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 200
    s = db.get(ContractorSubmission, sid)
    s.expires_on = expires
    db.commit()
    row, col = _row(login_as, org, COMPANY)
    patente = q.TEMPLATE.by_key["legal.patente"]
    assert row[col[ex.header(patente, ex.codes(q.TEMPLATE)["legal.patente"])]] == label

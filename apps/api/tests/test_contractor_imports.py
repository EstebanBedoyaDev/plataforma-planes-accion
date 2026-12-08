"""Importador de contratistas (reglas-negocio §11, regla 5): vista previa → confirmación → commit.

Excel sintéticos con datos ficticios (@example.com): nunca la lista real del cliente.
"""

from datetime import date

import openpyxl
import pytest
from sqlalchemy import select

from app.importers.excel_contractors import TEMPLATE_HEADERS, TEMPLATE_PATH, parse_workbook
from app.models import AuditLog, Contractor, ContractorImportBatch
from tests import factories as f
from tests.excel_builders import contractors_xlsx

BASE = "/api/v1/contratistas/importar"

# N.º, Categoría, También en, Servicio, Empresa, Contacto, Teléfono, Correo, Finca, Área, Origen, Qué cambió,
# Revisar, ¿Datos correctos?, Corrección
ROWS = [
    (1, "Transporte de Fruta", None, "Transporte de fruta", "Transportes Uno", "Persona Uno", "5555-0001",
     "uno@example.com", "Finca Norte", "Producción", "Lista", None, None, None, None),
    (2, "Maquinaria", "Riego", "Alquiler de maquinaria", "Maquinaria Dos", "Persona Dos", "5555-0002 / 5555-0003",
     "dos@example.com", None, "Producción", None, None, "Revisar teléfono", "No", None),
    (3, "Comedores", None, "Comedor", "Comedor Tres", "Persona Tres", None, "no es correo", "Finca Sur", None,
     None, None, None, None, None),
    (4, "Jardinería", None, None, "Empresa Rara", None, None, None, None, None, None, None, None, None, None),
    (5, "Seguridad", None, None, None, "Sin Empresa", None, None, None, None, None, None, None, None, None),
    (6, "Transporte de Fruta", None, None, "TRANSPORTES  UNO", None, None, None, None, None, None, None, None, None,
     None),
]  # fmt: skip


@pytest.fixture
def org(db, fixed_today):
    fixed_today(date(2026, 12, 7))
    gestora = f.user(db)
    gestora.contractor_manager = True
    db.commit()
    return {"gestora": gestora, "coord": f.user(db, "coordinador_planta"), "jefe": f.user(db)}


def _preview(client, data, name="contratistas.xlsx"):
    return client.post(f"{BASE}/vista-previa", files={"archivo": (name, data, "application/octet-stream")})


def _confirm(client, lote, data, *, accept=True):
    return client.post(
        f"{BASE}/{lote}/confirmar",
        files={"archivo": ("contratistas.xlsx", data, "application/octet-stream")},
        data={"acepta_omitidas": "true" if accept else "false"},
    )


def test_parse_the_client_sheet_format():
    prev = parse_workbook(contractors_xlsx(ROWS), "x.xlsx")
    assert prev.sheet == "Contratistas"
    assert [d.name for d in prev.drafts] == ["Transportes Uno", "Maquinaria Dos", "Comedor Tres"]
    dos = prev.drafts[1]
    assert [c.value for c in dos.categories] == ["maquinaria", "riego"]
    assert dos.fields["phone"] == "5555-0002 / 5555-0003"
    assert prev.drafts[2].fields["email"] is None  # correo inválido: sin correo
    assert [(s.row, s.reason) for s in prev.skipped] == [
        (5, "Categoría vacía o desconocida"),
        (6, "Sin empresa o nombre comercial"),
        (7, "Empresa repetida en el archivo (ya está en la fila 2)"),
    ]
    joined = " ".join(prev.warnings)
    assert "Fila 3: está marcada para corregir" in joined
    assert "Fila 4: el correo no es válido" in joined
    for secret in ("no es correo", "Revisar teléfono", "Jardinería"):
        assert secret not in joined


def test_parse_the_official_template():
    wb = openpyxl.load_workbook(TEMPLATE_PATH)
    ws = wb["Contratistas"]
    assert [c.value for c in ws[4]] == list(TEMPLATE_HEADERS)
    data = contractors_xlsx(
        [(1, "Riego", None, "Riego", "Riegos Ficticios", None, None, None, None, None)],
        headers=list(TEMPLATE_HEADERS),
        header_row=4,
    )
    prev = parse_workbook(data, "plantilla.xlsx")
    assert [d.name for d in prev.drafts] == ["Riegos Ficticios"]


def test_file_without_the_required_headers_is_422(db, org, login_as):
    data = contractors_xlsx([("x",)], headers=["Empresa"])
    r = _preview(login_as(org["gestora"]), data)
    assert r.status_code == 422
    assert "Categoría" in r.json()["detail"]


def test_preview_does_not_write_contractors_and_keeps_no_row_data(db, org, login_as):
    data = contractors_xlsx(ROWS)
    r = _preview(login_as(org["gestora"]), data)
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["contratistas"]) == 3 and len(body["omitidas"]) == 3
    assert any("Servicio general" in w for w in body["advertencias"])
    assert db.scalar(select(Contractor.id)) is None
    batch = db.scalar(select(ContractorImportBatch))
    assert batch.status == "preview"
    assert "Persona" not in str(batch.report) and "example.com" not in str(batch.report)


@pytest.mark.parametrize(("who", "code"), [("jefe", 403), ("coord", 200)])
def test_who_imports(db, org, login_as, who, code):
    assert _preview(login_as(org[who]), contractors_xlsx(ROWS)).status_code == code


def test_confirm_creates_all_with_service_scope_and_audit(db, org, login_as):
    c = login_as(org["gestora"])
    data = contractors_xlsx(ROWS)
    lote = _preview(c, data).json()["lote_id"]
    assert _confirm(c, lote, data, accept=False).status_code == 422  # hay omitidas: hay que aceptarlo
    r = _confirm(c, lote, data)
    assert r.status_code == 201, r.text
    assert r.json() == {"creados": 3, "omitidas": 3}  # para el aviso «N importados, M omitidos»
    rows = db.scalars(select(Contractor).order_by(Contractor.id)).all()
    assert [x.activity_scope for x in rows] == ["servicio_general"] * 3
    assert [x.template_version for x in rows] == ["4.0"] * 3
    logs = db.scalars(select(AuditLog).where(AuditLog.entity == "contractor", AuditLog.event == "import")).all()
    assert len(logs) == 3 and all(log.diff["lote"] == [None, lote] for log in logs)
    first = next(log.diff for log in logs if log.diff["name"] == [None, "Transportes Uno"])
    assert first["contact_name"] == first["phone"] == first["email"] == "cambió"
    assert first["farm"] == [None, "Finca Norte"]
    assert not any(s in str([log.diff for log in logs]) for s in ("Persona Uno", "5555-0001", "uno@example.com"))
    assert db.get(ContractorImportBatch, lote).status == "confirmado"
    assert _confirm(c, lote, data).status_code == 409  # ya confirmado


def test_existing_companies_are_skipped(db, org, login_as):
    c = login_as(org["gestora"])
    c.post("/api/v1/contratistas", json={"nombre": "Transportes Uno", "categorias": ["riego"]})
    body = _preview(c, contractors_xlsx(ROWS)).json()
    assert [x["nombre"] for x in body["contratistas"]] == ["Maquinaria Dos", "Comedor Tres"]
    assert {"fila": 2, "motivo": "Ya está registrada en la plataforma"} in body["omitidas"]


def test_confirm_with_another_file_is_409(db, org, login_as):
    c = login_as(org["gestora"])
    lote = _preview(c, contractors_xlsx(ROWS)).json()["lote_id"]
    assert _confirm(c, lote, contractors_xlsx(ROWS[:1])).status_code == 409
    assert db.scalar(select(Contractor.id)) is None


def test_only_the_author_confirms_or_discards(db, org, login_as):
    data = contractors_xlsx(ROWS)
    lote = _preview(login_as(org["gestora"]), data).json()["lote_id"]
    assert _confirm(login_as(org["coord"]), lote, data).status_code == 404
    c = login_as(org["gestora"])
    assert c.post(f"{BASE}/{lote}/descartar").status_code == 204
    assert _confirm(c, lote, data).status_code == 409
    events = [a.event for a in db.scalars(select(AuditLog).where(AuditLog.entity == "contractor_import"))]
    assert events == ["preview", "discard"]


def test_template_download(db, org, login_as):
    r = login_as(org["gestora"]).get(f"{BASE}/plantilla")
    assert r.status_code == 200
    assert "plantilla_contratistas.xlsx" in r.headers["content-disposition"]
    assert login_as(org["jefe"]).get(f"{BASE}/plantilla").status_code == 403


def test_company_registered_meanwhile_is_409_not_500(db, org, login_as, monkeypatch):
    """Otra persona registra la misma empresa entre el análisis y el alta: la clave única salta y responde 409."""
    from app.services import contractor_imports, contractors

    c = login_as(org["gestora"])
    data = contractors_xlsx(ROWS[:1])
    lote = _preview(c, data).json()["lote_id"]
    original = contractor_imports._parse

    def parse_then_race(s, *args, **kwargs):
        prev = original(s, *args, **kwargs)
        s.add(contractors.build({"name": "Transportes Uno"}, ["riego"], created_by=org["coord"].id))
        s.flush()
        return prev

    monkeypatch.setattr(contractor_imports, "_parse", parse_then_race)
    assert _confirm(c, lote, data).status_code == 409
    assert db.scalar(select(Contractor.id)) is None

"""Contratistas, etapa 1 (reglas-negocio §11): ficha, marcas de Usuarios, revisores por tema y contratos.

Datos ficticios (@example.com).
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.cli import fake_files
from app.config import utcnow
from app.models import AuditLog, Contractor, ContractorTopicReviewer, UserSession
from app.services.sessions import start_session
from tests import factories as f

BASE = "/api/v1/contratistas"
TODAY = date(2026, 12, 7)


@pytest.fixture
def org(db, fixed_today):
    fixed_today(TODAY)
    sso = f.dept(db, "SSO")
    return {
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, "usuario", {sso: "jefe"}),
        "gestora": _flagged(db, f.user(db, "usuario", name="Gestora Ficticia"), manager=True),
        "rev_legal": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("legal",)),
        "rev_sso": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("sso",)),
        "sin_marca": f.user(db, "usuario"),
    }


def _flagged(db, u, *, manager=False, reviewer=False, topics=()):
    u.contractor_manager, u.contractor_reviewer = manager, reviewer
    for t in topics:
        db.add(ContractorTopicReviewer(topic=t, user_id=u.id))
    db.commit()
    db.refresh(u)
    return u


def _audit(db, entity, event=None) -> list[AuditLog]:
    q = select(AuditLog).where(AuditLog.entity == entity)
    if event:
        q = q.where(AuditLog.event == event)
    return list(db.scalars(q.order_by(AuditLog.id)))


def _create(client, **over):
    body = {"nombre": "Transportes Ficticios", "categorias": ["transporte_fruta"], **over}
    return client.post(BASE, json=body)


# ---------- quién ve y quién edita ----------


@pytest.mark.parametrize(
    ("who", "code"),
    [
        ("admin", 200),
        ("coord", 200),
        ("gestora", 200),
        ("rev_legal", 200),
        ("rev_sso", 200),
        ("gerencia", 403),  # sin marca no ve el módulo (decisión del 2026-12-07)
        ("jefe", 403),
        ("sin_marca", 403),
    ],
)
def test_who_lists_contractors(db, org, login_as, who, code):
    assert login_as(org[who]).get(BASE).status_code == code


@pytest.mark.parametrize(("who", "code"), [("gestora", 201), ("coord", 201), ("admin", 201), ("rev_legal", 403)])
def test_who_creates(db, org, login_as, who, code):
    assert _create(login_as(org[who])).status_code == code


def test_detail_is_404_outside_the_module(db, org, login_as):
    cid = _create(login_as(org["gestora"])).json()["id"]
    assert login_as(org["gerencia"]).get(f"{BASE}/{cid}").status_code == 404
    assert login_as(org["rev_sso"]).get(f"{BASE}/{cid}").status_code == 200
    assert login_as(org["gestora"]).get(f"{BASE}/999").status_code == 404


def test_me_reports_the_contractor_permissions(db, org, login_as):
    me = login_as(org["rev_sso"]).get("/api/v1/auth/me").json()["permisos"]
    assert me["ver_contratistas"] and not me["gestionar_contratistas"]
    assert me["temas_revision"] == ["sso"]
    assert not me["ver_contratos"] and not me["gestionar_revisores"]
    coord = login_as(org["coord"]).get("/api/v1/auth/me").json()["permisos"]
    assert coord["temas_revision"] == ["legal", "laboral", "sso", "ambiental", "trazabilidad"]
    assert coord["gestionar_revisores"] and coord["ver_contratos"]
    assert login_as(org["rev_legal"]).get("/api/v1/auth/me").json()["permisos"]["ver_contratos"]


# ---------- ficha ----------


def test_create_with_the_whole_ficha_and_audit(db, org, login_as):
    r = _create(
        login_as(org["gestora"]),
        nombre="  Servicios   Ficticios ",
        categorias=["riego", "maquinaria"],
        contacto="Persona Ficticia",
        telefono="5555-0000",
        correo="Contacto@Example.com",
        razon_social="Servicios Ficticios, S.A.",
        nit="1234567-8",
        representante_legal="Representante Ficticio",
        trabajadores_asignados=9,
        trabajadores_totales=30,
        usa_subcontratistas=False,
        alcance="servicio_general",
        riesgo="alto",
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["nombre"] == "Servicios Ficticios"
    assert body["categorias"] == ["maquinaria", "riego"]
    assert body["correo"] == "contacto@example.com"
    cq = body["cuestionario"]
    assert (cq["codigo"], cq["version"], cq["tope_compromiso"]) == ("CUM-FOR-RSPO-01", "4.0", "2027-12-31")
    assert body["activo"] and body["editable"]
    [log] = _audit(db, "contractor", "create")
    assert log.user_id == org["gestora"].id
    assert log.diff["workers_assigned"] == [None, 9]
    assert log.diff["categorias"] == [[], ["maquinaria", "riego"]]
    assert log.diff["legal_name"] == [None, "Servicios Ficticios, S.A."]  # dato de la empresa: con valor
    # Datos personales: solo que cambiaron, nunca el valor (mínimo estricto, revisión del cliente del #37)
    for field in ("contact_name", "phone", "email", "legal_representative", "tax_id"):
        assert log.diff[field] == "cambió", field
    for secret in ("Persona Ficticia", "5555-0000", "contacto@example.com", "Representante Ficticio", "1234567-8"):
        assert secret not in str(log.diff)


@pytest.mark.parametrize(
    ("over", "campo"),
    [
        ({"categorias": []}, "categorias"),
        ({"nombre": ""}, "nombre"),
        ({"trabajadores_asignados": -1}, None),
        ({"correo": "no-es-correo"}, None),
        ({"finca": "x" * 101}, None),
        ({"alcance": "otro"}, "alcance"),
        ({"riesgo": "bajo"}, "riesgo"),
    ],
)
def test_invalid_ficha_is_422(db, org, login_as, over, campo):
    r = _create(login_as(org["gestora"]), **over)
    assert r.status_code == 422
    if campo:
        assert any(e["campo"].endswith(campo) for e in r.json()["errores"])
    assert db.scalar(select(Contractor.id)) is None


def test_the_same_company_is_not_registered_twice(db, org, login_as):
    c = login_as(org["gestora"])
    assert _create(c, nombre="Transportes Quimérico Inventado").status_code == 201
    assert _create(c, nombre="TRANSPORTES  QUIMERICO inventado").status_code == 409


def test_update_only_the_sent_fields_and_audit_the_diff(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c, telefono="5555-0000", finca="Finca Uno").json()["id"]
    r = c.patch(
        f"{BASE}/{cid}",
        json={"telefono": None, "correo": "nuevo@example.com", "trabajadores_asignados": 12, "categorias": ["riego"]},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["telefono"] is None and body["finca"] == "Finca Uno"
    assert body["trabajadores_asignados"] == 12 and body["categorias"] == ["riego"]
    [log] = _audit(db, "contractor", "update")
    assert log.diff == {
        "phone": "cambió",  # dato personal: sin valores (tampoco el anterior)
        "email": "cambió",
        "workers_assigned": [None, 12],
        "categorias": [["transporte_fruta"], ["riego"]],
    }


def test_update_without_changes_leaves_no_audit(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c, finca="Finca Uno").json()["id"]
    assert c.patch(f"{BASE}/{cid}", json={"finca": " Finca  Uno "}).status_code == 200
    assert _audit(db, "contractor", "update") == []


def test_renaming_to_an_existing_company_is_409(db, org, login_as):
    c = login_as(org["gestora"])
    _create(c, nombre="Empresa Uno")
    cid = _create(c, nombre="Empresa Dos").json()["id"]
    assert c.patch(f"{BASE}/{cid}", json={"nombre": "empresa uno"}).status_code == 409


def test_reviewer_cannot_edit(db, org, login_as):
    cid = _create(login_as(org["gestora"])).json()["id"]
    assert login_as(org["rev_legal"]).patch(f"{BASE}/{cid}", json={"finca": "X"}).status_code == 403


def test_deactivate_hides_from_the_list_and_blocks_edits(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c).json()["id"]
    assert c.post(f"{BASE}/{cid}/desactivar").json()["activo"] is False
    assert c.get(BASE).json() == []
    assert [x["id"] for x in c.get(f"{BASE}?incluir_inactivos=true").json()] == [cid]
    assert c.patch(f"{BASE}/{cid}", json={"finca": "X"}).status_code == 409
    assert c.post(f"{BASE}/{cid}/reactivar").json()["activo"] is True
    assert [log.event for log in _audit(db, "contractor")] == ["create", "deactivate", "reactivate"]


# ---------- marcas en Usuarios ----------


def _flags(client, uid, manager, reviewer):
    return client.put(
        f"/api/v1/users/{uid}/permisos-contratistas",
        json={"gestor_contratistas": manager, "revisor_contratistas": reviewer},
    )


def _open_sessions(db, user) -> int:
    return len(
        db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))).all()
    )


def test_marks_are_set_audited_and_close_the_sessions(db, org, login_as):
    target = org["sin_marca"]
    start_session(db, target, utcnow())
    db.commit()
    r = _flags(login_as(org["coord"]), target.id, True, False)
    assert r.status_code == 200, r.text
    assert r.json()["gestor_contratistas"] and not r.json()["revisor_contratistas"]
    [log] = _audit(db, "user", "contractor_flags_change")
    assert log.diff == {"contractor_manager": [False, True]}
    assert _open_sessions(db, target) == 0
    assert _audit(db, "user", "sessions_revoked")[-1].diff["motivo"] == "cambio_permisos_contratistas"


def test_removing_the_reviewer_mark_removes_the_topics(db, org, login_as):
    target = org["rev_sso"]
    r = _flags(login_as(org["admin"]), target.id, False, False)
    assert r.status_code == 200
    assert db.scalars(select(ContractorTopicReviewer).where(ContractorTopicReviewer.user_id == target.id)).all() == []
    [log] = _audit(db, "user", "contractor_flags_change")
    assert log.diff == {"contractor_reviewer": [True, False], "temas": [["sso"], []]}


@pytest.mark.parametrize(
    ("actor", "target", "code"),
    [
        ("coord", "gerencia", 403),
        ("admin", "gerencia", 200),
        ("admin", "coord", 403),
        ("admin", "admin", 403),  # ni a sí mismo: un admin ya puede todo
        ("gestora", "sin_marca", 403),
    ],
)
def test_who_sets_the_marks(db, org, login_as, actor, target, code):
    assert _flags(login_as(org[actor]), org[target].id, True, True).status_code == code


def test_admin_cannot_mark_another_admin(db, org, login_as):
    other = f.user(db, "admin")
    assert _flags(login_as(org["admin"]), other.id, True, False).status_code == 403


def test_promotion_to_a_global_role_clears_marks_and_topics(db, org, login_as):
    """§11.1: un admin o un Aprobador no lleva marcas; el admin tampoco revisa temas (nunca recibe avisos)."""
    target = org["rev_sso"]
    target.contractor_manager = True
    db.commit()
    r = login_as(org["admin"]).patch(f"/api/v1/users/{target.id}", json={"rol_global": "admin"})
    assert r.status_code == 200, r.text
    db.refresh(target)
    assert not target.contractor_manager and not target.contractor_reviewer
    assert db.scalars(select(ContractorTopicReviewer).where(ContractorTopicReviewer.user_id == target.id)).all() == []
    [log] = _audit(db, "user", "contractor_flags_change")
    assert log.diff == {
        "contractor_manager": [True, False],
        "contractor_reviewer": [True, False],
        "temas": [["sso"], []],
    }


def test_promotion_to_approver_keeps_topics(db, org, login_as):
    """Un Aprobador puede ser revisor de un tema sin la marca: pierde la marca, conserva el tema."""
    target = org["rev_sso"]
    assert login_as(org["admin"]).patch(f"/api/v1/users/{target.id}", json={"rol_global": "coordinador_planta"})
    db.refresh(target)
    assert not target.contractor_reviewer
    assert [t.topic for t in target.reviewer_topics] == ["sso"]


def test_approver_demoted_without_mark_leaves_the_topic(db, org, login_as):
    coord = org["coord"]
    assert login_as(org["admin"]).put(f"{BASE}/revisores/legal", json={"usuarios": [coord.id]}).status_code == 200
    r = login_as(org["admin"]).patch(f"/api/v1/users/{coord.id}", json={"rol_global": "usuario"})
    assert r.status_code == 200, r.text
    assert db.scalars(select(ContractorTopicReviewer).where(ContractorTopicReviewer.user_id == coord.id)).all() == []
    [log] = _audit(db, "user", "contractor_flags_change")
    assert log.diff == {"temas": [["legal"], []]}


def test_user_list_shows_the_marks_and_if_they_are_editable(db, org, login_as):
    users = {u["id"]: u for u in login_as(org["coord"]).get("/api/v1/users").json()}
    assert users[org["gestora"].id]["gestor_contratistas"] is True
    assert users[org["gestora"].id]["permisos_contratistas_editables"] is True
    assert users[org["gerencia"].id]["permisos_contratistas_editables"] is False


# ---------- revisores por tema ----------


def test_topics_without_an_active_reviewer_are_flagged(db, org, login_as):
    """«Este tema no tiene revisor: lo revisa el Aprobador»: sin asignados, o con todos inactivos."""
    c = login_as(org["coord"])
    flags = {t["tema"]: t["sin_revisor"] for t in c.get(f"{BASE}/revisores").json()["temas"]}
    assert flags == {"legal": False, "laboral": True, "sso": False, "ambiental": True, "trazabilidad": True}
    org["rev_sso"].active = False
    db.commit()
    flags = {t["tema"]: t["sin_revisor"] for t in c.get(f"{BASE}/revisores").json()["temas"]}
    assert flags["sso"] is True


def test_topic_reviewers_overview_and_change(db, org, login_as):
    c = login_as(org["coord"])
    body = c.get(f"{BASE}/revisores").json()
    temas = {t["tema"]: [u["id"] for u in t["revisores"]] for t in body["temas"]}
    assert temas["legal"] == [org["rev_legal"].id] and temas["ambiental"] == []
    candidatos = {u["id"] for u in body["candidatos"]}
    assert candidatos == {org["rev_legal"].id, org["rev_sso"].id, org["coord"].id}

    r = c.put(f"{BASE}/revisores/legal", json={"usuarios": [org["rev_sso"].id, org["coord"].id]})
    assert r.status_code == 200, r.text
    temas = {t["tema"]: {u["id"] for u in t["revisores"]} for t in r.json()["temas"]}
    assert temas["legal"] == {org["rev_sso"].id, org["coord"].id}
    logs = {log.entity_id: log.diff for log in _audit(db, "user", "contractor_topics_change")}
    assert logs[org["rev_legal"].id] == {"temas": [["legal"], []]}
    assert logs[org["rev_sso"].id] == {"temas": [["sso"], ["legal", "sso"]]}
    assert logs[org["coord"].id] == {"temas": [[], ["legal"]]}
    # el revisor nuevo ya revisa Legal (se lee de la BD en cada petición)
    me = login_as(org["rev_sso"]).get("/api/v1/auth/me").json()["permisos"]
    assert me["temas_revision"] == ["legal", "sso"] and me["ver_contratos"]


@pytest.mark.parametrize("who", ["gestora", "sin_marca", "admin"])
def test_only_eligible_people_are_topic_reviewers(db, org, login_as, who):
    r = login_as(org["coord"]).put(f"{BASE}/revisores/sso", json={"usuarios": [org[who].id]})
    assert r.status_code == 422


@pytest.mark.parametrize(("who", "code"), [("gestora", 403), ("rev_sso", 403), ("admin", 200)])
def test_who_manages_topic_reviewers(db, org, login_as, who, code):
    assert login_as(org[who]).get(f"{BASE}/revisores").status_code == code


# ---------- contratos ----------


def _contract(client, cid, data=None, *, numero="C-001", inicio="2026-01-01", fin="2026-12-31", name="contrato.pdf"):
    return client.post(
        f"{BASE}/{cid}/contratos",
        files={"archivo": (name, data if data is not None else fake_files.pdf(), "application/pdf")},
        data={"numero": numero, "inicio": inicio, "fin": fin},
    )


def test_contract_upload_and_history(db, org, login_as, storage_dir):
    c = login_as(org["gestora"])
    cid = _create(c).json()["id"]
    assert _contract(c, cid, numero="C-001").status_code == 201
    r = _contract(c, cid, numero="C-002", inicio="2027-01-01", fin="2027-12-31", name="../secreto.pdf")
    assert r.status_code == 201, r.text
    contratos = r.json()["contratos"]
    assert [k["numero"] for k in contratos] == ["C-002", "C-001"]  # el vigente primero
    assert contratos[1]["vencido"] is False and contratos[0]["archivo"] == "secreto.pdf"
    logs = _audit(db, "contractor_contract", "create")
    assert len(logs) == 2 and "secreto" not in str(logs[1].diff)


def test_contract_is_pdf_only(db, org, login_as, storage_dir):
    c = login_as(org["gestora"])
    cid = _create(c).json()["id"]
    assert _contract(c, cid, fake_files.png(), name="foto.pdf").status_code == 415
    assert list(storage_dir.glob("*")) in ([], [storage_dir / ".tmp"])


@pytest.mark.parametrize(
    ("over", "code"),
    [({"fin": "2025-12-31"}, 422), ({"numero": "  "}, 422), ({"inicio": "2026-12-31", "fin": "2026-12-31"}, 201)],
)
def test_contract_validations(db, org, login_as, over, code):
    c = login_as(org["gestora"])
    cid = _create(c).json()["id"]
    assert _contract(c, cid, **over).status_code == code


@pytest.mark.parametrize(("fin", "vencido"), [("2026-12-07", False), ("2026-12-06", True)])
def test_contract_expires_after_its_last_day(db, org, login_as, fin, vencido):
    """Vencido = fin anterior a hoy en la planta (TODAY = 2026-12-07): el último día todavía está vigente."""
    c = login_as(org["gestora"])
    cid = _create(c).json()["id"]
    assert _contract(c, cid, fin=fin).json()["contratos"][0]["vencido"] is vencido


def test_contract_uploadable_comes_from_the_api(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c).json()["id"]
    assert c.get(f"{BASE}/{cid}").json()["contrato_subible"] is True
    assert login_as(org["rev_legal"]).get(f"{BASE}/{cid}").json()["contrato_subible"] is False
    c.post(f"{BASE}/{cid}/desactivar")
    assert c.get(f"{BASE}/{cid}").json()["contrato_subible"] is False


def test_who_sees_and_downloads_contracts(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c).json()["id"]
    kid = _contract(c, cid).json()["contratos"][0]["id"]
    url = f"{BASE}/contratos/{kid}/archivo"
    for who in ("gestora", "coord", "admin", "rev_legal"):
        r = login_as(org[who]).get(url)
        assert r.status_code == 200, who
        assert r.headers["content-disposition"].startswith("attachment")
        assert r.headers["x-content-type-options"] == "nosniff"
    assert login_as(org["rev_sso"]).get(url).status_code == 403
    assert login_as(org["rev_sso"]).get(f"{BASE}/{cid}").json()["contratos"] == []
    assert login_as(org["gerencia"]).get(url).status_code == 404
    assert len(_audit(db, "contractor_contract", "download")) == 4


def test_reviewer_cannot_upload_a_contract(db, org, login_as):
    cid = _create(login_as(org["gestora"])).json()["id"]
    assert _contract(login_as(org["rev_legal"]), cid).status_code == 403


def test_no_contract_for_an_inactive_contractor(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c).json()["id"]
    c.post(f"{BASE}/{cid}/desactivar")
    assert _contract(c, cid).status_code == 409


def test_contract_upload_requires_content_length_and_has_a_cap(db, org):
    from app.main import _body_limit

    limit, _, required = _body_limit("POST", f"{BASE}/5/contratos")
    assert required and limit > 10 * 1024 * 1024
    assert _body_limit("POST", f"{BASE}/importar/vista-previa")[2] is True

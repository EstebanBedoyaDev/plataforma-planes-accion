"""Cuestionario de los contratistas (reglas-negocio §11.5–§11.8): responder, subir, revisar, bandeja y resumen.

Datos ficticios (@example.com).
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.cli import fake_files
from app.config import utcnow
from app.domain import contractor_questionnaire as q
from app.models import AuditLog, ContractorSubmission, ContractorTopicReviewer, Notification
from tests import factories as f
from tests import file_builders as fb

BASE = "/api/v1/contratistas"
TODAY = date(2026, 12, 7)
FICHA = {
    "razon_social": "Servicios Ficticios, S.A.",
    "nit": "1234567-8",
    "representante_legal": "Representante Ficticio",
    "trabajadores_asignados": 5,
    "alcance": "servicio_general",
    "riesgo": "medio",
}


@pytest.fixture
def org(db, fixed_today):
    fixed_today(TODAY)
    return {
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "gestora": _flagged(db, f.user(db, "usuario", name="Gestora Ficticia"), manager=True),
        "gestor2": _flagged(db, f.user(db, "usuario", name="Gestor Ficticio"), manager=True),
        "rev_legal": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("legal",)),
        "rev_sso": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("sso",)),
        "rev_sin_tema": _flagged(db, f.user(db, "usuario"), reviewer=True),
    }


def _flagged(db, u, *, manager=False, reviewer=False, topics=()):
    u.contractor_manager, u.contractor_reviewer = manager, reviewer
    for t in topics:
        db.add(ContractorTopicReviewer(topic=t, user_id=u.id))
    db.commit()
    db.refresh(u)
    return u


def _create(client, name="Servicios Ficticios", **over):
    body = {"nombre": name, "categorias": ["transporte_fruta"], **FICHA, **over}
    r = client.post(BASE, json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _upload(client, cid, key, data=None, name="documento.pdf"):
    return client.post(
        f"{BASE}/{cid}/requisitos/{key}/archivos",
        files={"archivo": (name, data if data is not None else fake_files.pdf(), "application/pdf")},
    )


def _answer(client, cid, key, respuesta, **body):
    return client.post(f"{BASE}/{cid}/requisitos/{key}/respuesta", json={"respuesta": respuesta, **body})


def _req(detail, key):
    for s in detail["cuestionario"]["secciones"]:
        for r in s["requisitos"]:
            if r["clave"] == key:
                return r
    raise AssertionError(key)


def _audit(db, entity, event=None) -> list[AuditLog]:
    sel = select(AuditLog).where(AuditLog.entity == entity)
    if event:
        sel = sel.where(AuditLog.event == event)
    return list(db.scalars(sel.order_by(AuditLog.id)))


# ---------- ficha con el cuestionario ----------


def test_detail_brings_the_questionnaire_and_progress(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c)
    d = c.get(f"{BASE}/{cid}").json()
    assert [s["numero"] for s in d["cuestionario"]["secciones"]] == [1, 2, 3, 4, 5, 6]
    assert d["cuestionario"]["codigo"] == "CUM-FOR-RSPO-01" and d["cuestionario"]["version"] == "4.0"
    assert (d["estado"], d["chequeados"], d["aplicables"]) == ("pendiente", 0, 29)
    assert len(d["faltantes"]) == 29 and d["faltantes_ficha"] == []
    assert d["codigo_pais"] == "502"
    assert _req(d, "sso.plan_sso")["aplica"] == "no_aplica"  # 5 trabajadores: Plan de Prevención
    assert _req(d, "sso.plan_prevencion")["respondible"] is True
    assert _req(d, "legal.declaracion")["respuestas_permitidas"] == ["si"]
    lst = c.get(BASE).json()[0]
    assert (lst["estado"], lst["chequeados"], lst["aplicables"]) == ("pendiente", 0, 29)


def test_missing_workers_leaves_requirements_undetermined(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c, trabajadores_asignados=None)
    d = c.get(f"{BASE}/{cid}").json()
    assert _req(d, "sso.monitor")["aplica"] == "sin_determinar"
    assert "Trabajadores asignados al servicio" in d["faltantes_ficha"]
    assert _answer(c, cid, "sso.monitor", "na", nota="x").status_code == 409


def test_reviewer_sees_but_does_not_answer(db, org, login_as):
    cid = _create(login_as(org["gestora"]))
    c = login_as(org["rev_legal"])
    d = c.get(f"{BASE}/{cid}").json()
    assert _req(d, "legal.escritura")["respondible"] is False
    assert _upload(c, cid, "legal.escritura").status_code == 403
    assert _answer(c, cid, "legal.escritura", "na", nota="No tiene").status_code == 403


# ---------- «Sí» con archivos ----------


def test_files_join_the_same_submission_until_reviewed(db, org, login_as, storage_dir):
    c = login_as(org["gestora"])
    cid = _create(c)
    assert _upload(c, cid, "legal.escritura", fake_files.pdf("uno")).status_code == 201
    r = _upload(c, cid, "legal.escritura", fb.png(), name="foto.png")
    assert r.status_code == 201
    env = _req(r.json(), "legal.escritura")["envio"]
    assert (env["respuesta"], env["estado"]) == ("si", "por_revisar")
    assert [a["tipo"] for a in env["archivos"]] == ["application/pdf", "image/png"]
    assert [a["previsualizable"] for a in env["archivos"]] == [True, True]
    assert db.scalar(select(ContractorSubmission.id).where(ContractorSubmission.id != env["id"])) is None


def test_same_file_twice_in_one_requirement_is_rejected_but_reusable_elsewhere(db, org, login_as, storage_dir):
    c = login_as(org["gestora"])
    cid = _create(c)
    data = fake_files.pdf("compartido")
    assert _upload(c, cid, "legal.escritura", data).status_code == 201
    r = _upload(c, cid, "legal.escritura", data)
    assert r.status_code == 409 and r.json()["detail"] == "Este archivo ya se subió para este requisito"
    assert _upload(c, cid, "legal.nombramiento", data).status_code == 201


@pytest.mark.parametrize(
    ("data", "name"),
    [
        pytest.param(fb.docx(vba=True), "politica.docx", id="docx-con-macros"),
        pytest.param(fb.xlsm(), "datos.xlsx", id="xlsm"),
        pytest.param(fb.HTML, "doc.pdf", id="html"),
    ],
)
def test_type_is_decided_by_content(db, org, login_as, storage_dir, data, name):
    c = login_as(org["gestora"])
    cid = _create(c)
    r = _upload(c, cid, "laboral.trabajo_infantil", data, name=name)
    assert r.status_code == 415 and name not in r.text
    assert db.scalars(select(ContractorSubmission)).all() == []


def test_word_and_excel_are_accepted_without_preview(db, org, login_as, storage_dir):
    c = login_as(org["gestora"])
    cid = _create(c)
    r = _upload(c, cid, "laboral.trabajo_infantil", fb.docx(), name="politica.docx")
    assert r.status_code == 201
    (a,) = _req(r.json(), "laboral.trabajo_infantil")["envio"]["archivos"]
    assert a["previsualizable"] is False


def test_file_limit_per_submission(db, org, login_as, storage_dir, monkeypatch):
    from app.services import contractor_answers

    monkeypatch.setattr(contractor_answers, "MAX_FILES", 2)
    c = login_as(org["gestora"])
    cid = _create(c)
    for i in range(2):
        assert _upload(c, cid, "legal.rtu", fake_files.pdf(f"p{i}")).status_code == 201
    assert _upload(c, cid, "legal.rtu", fake_files.pdf("p3")).status_code == 409


# ---------- «Sí» sin archivo, «No» y «N/A» ----------


@pytest.mark.parametrize(
    ("nota", "code"), [(None, 422), ("   ", 422), ("x" * 501, 422), ("Lo declara por escrito", 200)]
)
def test_yes_without_file_needs_an_observation(db, org, login_as, nota, code):
    c = login_as(org["gestora"])
    cid = _create(c)
    r = _answer(c, cid, "laboral.cuotas_reclutamiento", "si", nota=nota)
    assert r.status_code == code
    if code == 200:
        env = _req(r.json(), "laboral.cuotas_reclutamiento")["envio"]
        assert (env["respuesta"], env["nota"], env["archivos"]) == ("si", "Lo declara por escrito", [])


def test_declaration_needs_a_file_and_only_takes_yes(db, org, login_as, storage_dir):
    c = login_as(org["gestora"])
    cid = _create(c)
    assert _answer(c, cid, "legal.declaracion", "si", nota="Firmada").status_code == 422
    assert _answer(c, cid, "legal.declaracion", "na", nota="No").status_code == 422
    assert _answer(c, cid, "legal.declaracion", "no", compromiso="2027-01-31").status_code == 422
    assert _upload(c, cid, "legal.declaracion").status_code == 201


@pytest.mark.parametrize(
    ("compromiso", "code"),
    [(None, 422), ("2026-12-06", 422), ("2026-12-07", 200), ("2027-12-31", 200), ("2028-01-01", 422)],
)
def test_no_needs_a_commitment_date_within_the_template_cap(db, org, login_as, compromiso, code):
    c = login_as(org["gestora"])
    cid = _create(c)
    r = _answer(c, cid, "sso.matriz_peligros", "no", compromiso=compromiso)
    assert r.status_code == code
    if code == 200:
        assert _req(r.json(), "sso.matriz_peligros")["envio"]["compromiso"] == compromiso


@pytest.mark.parametrize(("nota", "code"), [(None, 422), ("  ", 422), ("x" * 501, 422), ("No usa químicos", 200)])
def test_na_needs_an_explanation(db, org, login_as, nota, code):
    c = login_as(org["gestora"])
    cid = _create(c)
    assert _answer(c, cid, "ambiental.licencia", "na", nota=nota).status_code == code


def test_not_applicable_requirement_and_inactive_contractor(db, org, login_as, storage_dir):
    c = login_as(org["gestora"])
    cid = _create(c)
    assert _answer(c, cid, "sso.comite_bipartito", "na", nota="x").status_code == 409  # 5 trabajadores
    assert _upload(c, cid, "traza.origen_rff").status_code == 409  # servicio general
    assert _answer(c, cid, "no.existe", "na", nota="x").status_code == 404
    assert c.post(f"{BASE}/{cid}/desactivar").status_code == 200
    assert _answer(c, cid, "legal.rtu", "na", nota="x").status_code == 409
    assert _upload(c, cid, "legal.rtu").status_code == 409


def test_a_new_answer_replaces_the_pending_one(db, org, login_as):
    c = login_as(org["gestora"])
    cid = _create(c)
    _answer(c, cid, "legal.patente", "na", nota="No aplica a su giro")
    r = _answer(c, cid, "legal.patente", "no", compromiso="2027-03-31")
    env = _req(r.json(), "legal.patente")["envio"]
    assert (env["respuesta"], env["estado"]) == ("no", "por_revisar")
    rows = db.scalars(select(ContractorSubmission).order_by(ContractorSubmission.id)).all()
    assert [s.status for s in rows] == ["reemplazada", "por_revisar"]
    assert len(login_as(org["rev_legal"]).get(f"{BASE}/por-revisar").json()) == 1


# ---------- revisión ----------


def _pending_id(db, key):
    return db.scalar(
        select(ContractorSubmission.id).where(
            ContractorSubmission.requirement_key == key, ContractorSubmission.status == "por_revisar"
        )
    )


def test_review_by_topic(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    _answer(g, cid, "legal.patente", "na", nota="Sin patente")
    sid = _pending_id(db, "legal.patente")
    assert login_as(org["rev_sso"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 403
    assert login_as(org["gestor2"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 403
    r = login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar")
    assert r.status_code == 200 and r.json()["estado"] == "aceptado"
    assert login_as(org["coord"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 409
    d = g.get(f"{BASE}/{cid}").json()
    assert d["chequeados"] == 1 and "Patente de comercio" not in d["faltantes"]
    assert _req(d, "legal.patente")["respondible"] is False
    assert _answer(g, cid, "legal.patente", "si", nota="otra").status_code == 409  # aceptado: no se cambia


def test_nobody_reviews_what_they_submitted_or_uploaded(db, org, login_as, storage_dir):
    coord = login_as(org["coord"])
    cid = _create(coord)
    _answer(coord, cid, "legal.patente", "na", nota="Sin patente")
    sid = _pending_id(db, "legal.patente")
    assert _req(coord.get(f"{BASE}/{cid}").json(), "legal.patente")["revisable"] is False
    assert coord.post(f"{BASE}/envios/{sid}/aceptar").status_code == 403
    # Subió un archivo a un envío que empezó otro: tampoco lo revisa
    g = login_as(org["gestora"])
    _upload(g, cid, "legal.rtu", fake_files.pdf("a"))
    _upload(coord, cid, "legal.rtu", fake_files.pdf("b"))
    assert coord.post(f"{BASE}/envios/{_pending_id(db, 'legal.rtu')}/aceptar").status_code == 403
    assert login_as(org["admin"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 200


def test_reject_needs_a_reason_and_notifies_the_managers(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    _answer(g, cid, "sso.epp", "si", nota="Entrega EPP")
    sid = _pending_id(db, "sso.epp")
    rev = login_as(org["rev_sso"])
    assert rev.post(f"{BASE}/envios/{sid}/rechazar", json={"motivo": "  "}).status_code == 422
    r = rev.post(f"{BASE}/envios/{sid}/rechazar", json={"motivo": "Falta la firma"})
    assert r.status_code == 200 and (r.json()["estado"], r.json()["motivo"]) == ("rechazado", "Falta la firma")
    notes = db.scalars(select(Notification).where(Notification.kind == "contratista_rechazado")).all()
    assert sorted(n.user_id for n in notes) == sorted([org["gestora"].id, org["gestor2"].id])
    assert all(n.data == {"contratista_id": cid, "envio_id": sid} for n in notes)
    d = g.get(f"{BASE}/{cid}").json()
    assert "Entrega de EPP" in d["faltantes"] and _req(d, "sso.epp")["respondible"] is True
    (log,) = _audit(db, "contractor_submission", "reject")
    assert "Falta la firma" not in str(log.diff)


def test_a_reviewer_who_manages_is_not_notified_of_their_own_rejection(db, org, login_as):
    both = _flagged(db, f.user(db, "usuario"), manager=True, reviewer=True, topics=("sso",))
    g = login_as(org["gestora"])
    cid = _create(g)
    _answer(g, cid, "sso.epp", "si", nota="Entrega EPP")
    login_as(both).post(f"{BASE}/envios/{_pending_id(db, 'sso.epp')}/rechazar", json={"motivo": "Ilegible"})
    users = {n.user_id for n in db.scalars(select(Notification))}
    assert both.id not in users and org["gestora"].id in users


# ---------- bandeja ----------


def test_inbox_shows_my_topics_oldest_first_without_my_own_or_inactive(db, org, login_as):
    g = login_as(org["gestora"])
    a = _create(g, "Contratista A")
    b = _create(g, "Contratista B")
    _answer(g, b, "legal.patente", "na", nota="x")
    _answer(g, a, "legal.rtu", "na", nota="x")
    _answer(g, a, "sso.epp", "si", nota="x")
    rev = login_as(org["rev_legal"])
    items = rev.get(f"{BASE}/por-revisar").json()
    assert [(i["contratista"]["nombre"], i["requisito"]["clave"]) for i in items] == [
        ("Contratista B", "legal.patente"),
        ("Contratista A", "legal.rtu"),
    ]
    assert items[0]["requisito"]["tema"] == "legal" and items[0]["envio"]["nota"] == "x"
    g.post(f"{BASE}/{b}/desactivar")
    assert [i["contratista"]["id"] for i in rev.get(f"{BASE}/por-revisar").json()] == [a]
    assert login_as(org["rev_sin_tema"]).get(f"{BASE}/por-revisar").status_code == 403
    coord = login_as(org["coord"])
    _answer(coord, a, "legal.escritura", "na", nota="x")
    keys = [i["requisito"]["clave"] for i in coord.get(f"{BASE}/por-revisar").json()]
    assert "legal.escritura" not in keys and {"legal.rtu", "sso.epp"} <= set(keys)


# ---------- archivos ----------


def test_file_access_by_topic_and_audited_without_name(db, org, login_as, storage_dir):
    g = login_as(org["gestora"])
    cid = _create(g)
    r = _upload(g, cid, "legal.escritura", name="escritura-secreta.pdf")
    (a,) = _req(r.json(), "legal.escritura")["envio"]["archivos"]
    url = f"{BASE}/archivos/{a['id']}"
    sso = login_as(org["rev_sso"])
    assert _req(sso.get(f"{BASE}/{cid}").json(), "legal.escritura")["envio"]["archivos"] == []
    assert sso.get(url).status_code == 403
    r = login_as(org["rev_legal"]).get(url, params={"vista": "true"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"].startswith("attachment")
    assert g.get(url).status_code == 200
    assert [x.event for x in _audit(db, "contractor_file")] == ["create", "view", "download"]
    assert "escritura-secreta" not in str([x.diff for x in db.scalars(select(AuditLog))])
    assert login_as(f.user(db, "usuario")).get(url).status_code == 404


# ---------- estado y resumen ----------


def _accept_all(db, cid, *, no: str | None = None):
    for r in q.TEMPLATE.requirements:
        if q.applicable(r, q.Ficha(workers_assigned=5, activity_scope="servicio_general", **_ficha_rest())) is not (
            q.Applies.YES
        ):
            continue
        db.add(
            ContractorSubmission(
                contractor_id=cid,
                requirement_key=r.key,
                answer="no" if r.key == no else "si",
                commitment_date=date(2027, 6, 30) if r.key == no else None,
                status="aceptado",
                submitted_by=1,
                submitted_at=utcnow(),
            )
        )
    db.commit()


def _ficha_rest():
    return {"legal_name": "x", "tax_id": "x", "legal_representative": "x", "risk_level": "medio"}


def test_status_complete_and_with_commitments(db, org, login_as):
    g = login_as(org["gestora"])
    a = _create(g, "Completo")
    b = _create(g, "Con compromisos")
    _accept_all(db, a)
    _accept_all(db, b, no="sso.matriz_peligros")
    rows = {x["nombre"]: x for x in g.get(BASE).json()}
    assert (rows["Completo"]["estado"], rows["Completo"]["chequeados"]) == ("completo", 29)
    assert rows["Con compromisos"]["estado"] == "con_compromisos"
    # Si la ficha cambia, lo que deja de aplicar no cuenta y lo nuevo falta
    g.patch(f"{BASE}/{a}", json={"trabajadores_asignados": 12})
    d = g.get(f"{BASE}/{a}").json()
    assert (d["estado"], d["aplicables"]) == ("pendiente", 28)
    assert set(d["faltantes"]) == {"Plan de SSO", "Comité bipartito"}


def test_summary_by_category_and_topic(db, org, login_as):
    g = login_as(org["gestora"])
    a = _create(g, "Uno", categorias=["transporte_fruta", "seguridad"])
    _create(g, "Dos")
    _accept_all(db, a)
    b = _create(g, "Tres")
    _answer(g, b, "legal.rtu", "na", nota="x")
    _answer(g, b, "sso.epp", "si", nota="x")
    s = login_as(org["rev_sso"]).get(f"{BASE}/resumen").json()
    cats = {x["categoria"]: x for x in s["categorias"]}
    assert (cats["transporte_fruta"]["completos"], cats["transporte_fruta"]["pendientes"]) == (1, 2)
    assert cats["seguridad"]["completos"] == 1
    temas = {x["tema"]: x["por_revisar"] for x in s["temas"]}
    assert temas == {"legal": 1, "laboral": 0, "sso": 1, "ambiental": 0, "trazabilidad": 0}


def test_audit_never_holds_free_texts(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    _answer(g, cid, "ambiental.licencia", "na", nota="Texto libre secreto")
    (log,) = _audit(db, "contractor_submission", "create")
    assert log.diff["requisito"] == "ambiental.licencia" and log.diff["nota"] is True
    assert "Texto libre secreto" not in str(log.diff)


def test_requirement_upload_requires_content_length_and_has_a_cap():
    import re
    from pathlib import Path

    from app.main import _body_limit

    limit, _, required = _body_limit("POST", f"{BASE}/5/requisitos/legal.escritura/archivos")
    assert required and limit > 10 * 1024 * 1024
    caddy = (Path(__file__).parents[3] / "infra" / "caddy" / "Caddyfile").read_text()
    pattern = re.search(r"path_regexp (\S+)", caddy).group(1)
    assert re.match(pattern, f"{BASE}/5/requisitos/legal.escritura/archivos")


def test_a_requirement_that_no_longer_applies_is_not_reviewed(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)  # 5 trabajadores: aplica el Plan de Prevención
    _answer(g, cid, "sso.plan_prevencion", "si", nota="Lo tiene")
    sid = _pending_id(db, "sso.plan_prevencion")
    g.patch(f"{BASE}/{cid}", json={"trabajadores_asignados": 12})
    rev = login_as(org["rev_sso"])
    assert _req(rev.get(f"{BASE}/{cid}").json(), "sso.plan_prevencion")["revisable"] is False
    assert rev.post(f"{BASE}/envios/{sid}/aceptar").status_code == 409


def test_a_replaced_file_can_be_uploaded_again(db, org, login_as, storage_dir):
    g = login_as(org["gestora"])
    cid = _create(g)
    data = fake_files.pdf("vuelve")
    assert _upload(g, cid, "legal.rtu", data).status_code == 201
    assert _answer(g, cid, "legal.rtu", "na", nota="Se equivocó").status_code == 200
    assert _upload(g, cid, "legal.rtu", data).status_code == 201


def test_request_list_only_for_managers_of_active_contractors(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    assert len(g.get(f"{BASE}/{cid}").json()["faltantes"]) == 29
    assert login_as(org["rev_legal"]).get(f"{BASE}/{cid}").json()["faltantes"] == []
    g.post(f"{BASE}/{cid}/desactivar")
    assert g.get(f"{BASE}/{cid}").json()["faltantes"] == []

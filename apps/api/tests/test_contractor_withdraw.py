"""Quitar lo que se subió por error (fase 11, reglas-negocio §11.5): un archivo de un envío por revisar o una respuesta
por revisar sin archivo. Lo quita quien lo subió o envió, o un Aprobador. Datos ficticios (@example.com)."""

from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cli import fake_files
from app.domain import contractor_questionnaire as q
from app.domain import permissions as p
from app.domain.contractors import Topic
from app.models import AuditLog, ContractorFile, ContractorSubmission, Notification
from app.services import contractor_answers
from tests import factories as f
from tests.test_contractor_answers_api import BASE, _answer, _create, _flagged, _req, _upload

TODAY = date(2026, 12, 7)
NAME = "Nombre-secreto-del-archivo-4471.pdf"
KEY = "legal.rtu"


@pytest.fixture
def org(db, fixed_today):
    fixed_today(TODAY)
    return {
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "gestora": _flagged(db, f.user(db, "usuario", name="Gestora Ficticia"), manager=True),
        "gestor2": _flagged(db, f.user(db, "usuario", name="Gestor Ficticio"), manager=True),
        "rev_legal": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("legal",)),
    }


def _stored(storage_dir) -> list:
    return sorted(x.name for x in storage_dir.rglob("*") if x.is_file()) if storage_dir.exists() else []


def _audit(db, entity, event) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == entity, AuditLog.event == event)))


def _files(client, cid, key=KEY) -> list[dict]:
    return _req(client.get(f"{BASE}/{cid}").json(), key)["envio"]["archivos"]


def _two_files(org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _upload(g, cid, KEY, fake_files.pdf("uno"), name=NAME).status_code == 201
    assert _upload(g, cid, KEY, fake_files.pdf("dos")).status_code == 201
    return g, cid


# ---------- permisos ----------

REVIEWER = p.Actor(p.GlobalRole.USUARIO, contractor_reviewer=True, reviewer_topics=frozenset({Topic.LEGAL}))


@pytest.mark.parametrize(
    ("actor", "author", "expected"),
    [
        (p.Actor(p.GlobalRole.COORDINADOR_PLANTA), False, True),
        (p.Actor(p.GlobalRole.ADMIN), False, True),
        (p.Actor(p.GlobalRole.USUARIO, contractor_manager=True), True, True),
        (p.Actor(p.GlobalRole.USUARIO, contractor_manager=True), False, False),
        (REVIEWER, True, False),
        (p.Actor(p.GlobalRole.USUARIO, active=False, contractor_manager=True), True, False),
        (p.Actor(p.GlobalRole.GERENCIA), True, False),
    ],
)
def test_can_withdraw_requirement(actor, author, expected):
    assert p.can_withdraw_requirement(actor, actor_is_author=author) is expected


# ---------- quitar un archivo ----------


def test_uploader_removes_one_file_and_the_rest_stays(db, org, login_as, storage_dir):
    g, cid = _two_files(org, login_as)
    files = _files(g, cid)
    assert all(x["retirable"] for x in files)
    assert len(_stored(storage_dir)) == 2
    r = g.delete(f"{BASE}/archivos/{files[0]['id']}")
    assert r.status_code == 200, r.text
    req = _req(r.json(), KEY)
    assert req["envio"]["estado"] == "por_revisar"
    assert [x["id"] for x in req["envio"]["archivos"]] == [files[1]["id"]]
    assert len(_stored(storage_dir)) == 1
    (log,) = _audit(db, "contractor_file", "withdraw")
    assert log.entity_id == files[0]["id"] and log.user_id == org["gestora"].id
    assert set(log.diff) == {"submission_id", "mime", "size", "sha256"}
    assert NAME not in str(log.diff)
    assert not _audit(db, "contractor_submission", "withdraw")


def test_removing_the_last_file_withdraws_the_submission(db, org, login_as, storage_dir):
    g, cid = _two_files(org, login_as)
    sid = _req(g.get(f"{BASE}/{cid}").json(), KEY)["envio"]["id"]
    for x in _files(g, cid):
        assert g.delete(f"{BASE}/archivos/{x['id']}").status_code == 200
    detail = g.get(f"{BASE}/{cid}").json()
    req = _req(detail, KEY)
    assert req["envio"] is None  # vuelve a «Lo que falta»: sin respuesta vigente
    assert "Constancia RTU" in detail["faltantes"]
    assert _stored(storage_dir) == []
    db.expire_all()
    assert db.get(ContractorSubmission, sid).status == q.Review.RETIRADA
    (log,) = _audit(db, "contractor_submission", "withdraw")
    assert log.diff == {"status": ["por_revisar", "retirada"], "requisito": KEY}
    # el mismo archivo se puede volver a subir (lo retirado no cuenta como duplicado)
    assert _upload(g, cid, KEY, fake_files.pdf("uno")).status_code == 201


def test_approver_removes_a_file_someone_else_uploaded(db, org, login_as, storage_dir):
    g, cid = _two_files(org, login_as)
    fid = _files(g, cid)[0]["id"]
    for who in ("coord", "admin"):
        assert _files(login_as(org[who]), cid)[0]["retirable"]
    assert login_as(org["coord"]).delete(f"{BASE}/archivos/{fid}").status_code == 200
    assert len(_stored(storage_dir)) == 1


@pytest.mark.parametrize("who", ["gestor2", "rev_legal"])
def test_others_cannot_remove_a_file(db, org, login_as, storage_dir, who):
    g, cid = _two_files(org, login_as)
    fid = _files(g, cid)[0]["id"]
    c = login_as(org[who])
    detail = c.get(f"{BASE}/{cid}").json()
    assert not any(x["retirable"] for x in _req(detail, KEY)["envio"]["archivos"])
    assert c.delete(f"{BASE}/archivos/{fid}").status_code == 403
    assert len(_stored(storage_dir)) == 2


@pytest.mark.parametrize("outcome", ["aceptar", "rechazar"])
def test_reviewed_files_are_never_removed(db, org, login_as, storage_dir, outcome):
    g, cid = _two_files(org, login_as)
    sid = _req(g.get(f"{BASE}/{cid}").json(), KEY)["envio"]["id"]
    body = {"motivo": "Ilegible"} if outcome == "rechazar" else None
    assert login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/{outcome}", json=body).status_code == 200
    files = _files(g, cid)
    assert not any(x["retirable"] for x in files)
    r = login_as(org["coord"]).delete(f"{BASE}/archivos/{files[0]['id']}")
    assert r.status_code == 409
    assert len(_stored(storage_dir)) == 2


def test_inactive_contractor_files_are_not_removed(db, org, login_as, storage_dir):
    g, cid = _two_files(org, login_as)
    fid = _files(g, cid)[0]["id"]
    assert login_as(org["coord"]).post(f"{BASE}/{cid}/desactivar").status_code == 200
    assert g.delete(f"{BASE}/archivos/{fid}").status_code == 409
    assert len(_stored(storage_dir)) == 2


def test_unknown_file_is_404(db, org, login_as):
    assert login_as(org["gestora"]).delete(f"{BASE}/archivos/999").status_code == 404


def test_storage_is_kept_when_the_commit_fails(db, org, login_as, storage_dir, monkeypatch):
    """El archivo físico se borra solo después del commit: si la transacción falla, sigue en disco."""
    g, cid = _two_files(org, login_as)
    fid = _files(g, cid)[0]["id"]

    def boom(*a, **k):
        raise RuntimeError("fallo simulado")

    monkeypatch.setattr(Session, "commit", boom)
    with pytest.raises(RuntimeError):
        g.delete(f"{BASE}/archivos/{fid}")
    assert len(_stored(storage_dir)) == 2


# ---------- retirar una respuesta sin archivo ----------


@pytest.mark.parametrize(
    ("key", "body"),
    [
        ("laboral.cuotas_reclutamiento", {"respuesta": "si", "nota": "Declarado"}),
        ("sso.matriz_peligros", {"respuesta": "no", "compromiso": "2027-01-31"}),
        ("ambiental.licencia", {"respuesta": "na", "nota": "No aplica a su servicio"}),
    ],
)
def test_author_withdraws_a_pending_answer_without_files(db, org, login_as, key, body):
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _answer(g, cid, key, **body).status_code == 200
    req = _req(g.get(f"{BASE}/{cid}").json(), key)
    assert req["retirable"]
    r = g.post(f"{BASE}/envios/{req['envio']['id']}/retirar")
    assert r.status_code == 200, r.text
    assert _req(r.json(), key)["envio"] is None
    (log,) = _audit(db, "contractor_submission", "withdraw")
    assert log.diff == {"status": ["por_revisar", "retirada"], "requisito": key}
    assert body.get("nota", "#") not in str(log.diff)


def test_withdraw_answer_permissions_and_states(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _answer(g, cid, "sso.matriz_peligros", "no", compromiso="2027-01-31").status_code == 200
    sid = _req(g.get(f"{BASE}/{cid}").json(), "sso.matriz_peligros")["envio"]["id"]
    other = login_as(org["gestor2"])
    assert not _req(other.get(f"{BASE}/{cid}").json(), "sso.matriz_peligros")["retirable"]
    assert other.post(f"{BASE}/envios/{sid}/retirar").status_code == 403
    assert login_as(org["coord"]).post(f"{BASE}/envios/{sid}/retirar").status_code == 200
    assert login_as(org["coord"]).post(f"{BASE}/envios/{sid}/retirar").status_code == 409  # ya no está por revisar


def test_answer_with_files_is_withdrawn_file_by_file(db, org, login_as):
    g, cid = _two_files(org, login_as)
    req = _req(g.get(f"{BASE}/{cid}").json(), KEY)
    assert not req["retirable"]
    assert g.post(f"{BASE}/envios/{req['envio']['id']}/retirar").status_code == 409


def test_withdrawing_after_a_rejection_goes_back_to_the_rejection(db, org, login_as):
    """Rechazado → subir otro por error → quitarlo: el rechazado vuelve a ser el último y su aviso sigue abierto."""
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _upload(g, cid, KEY, fake_files.pdf("primero")).status_code == 201
    first = _req(g.get(f"{BASE}/{cid}").json(), KEY)["envio"]["id"]
    rev = login_as(org["rev_legal"])
    assert rev.post(f"{BASE}/envios/{first}/rechazar", json={"motivo": "Ilegible"}).status_code == 200
    assert _upload(g, cid, KEY, fake_files.pdf("segundo")).status_code == 201
    fid = _files(g, cid)[0]["id"]
    assert g.delete(f"{BASE}/archivos/{fid}").status_code == 200
    detail = g.get(f"{BASE}/{cid}").json()
    req = _req(detail, KEY)
    assert (req["envio"]["id"], req["envio"]["estado"]) == (first, "rechazado")
    assert "Constancia RTU" in detail["faltantes"]
    notes = db.scalars(select(Notification).where(Notification.kind == "contratista_rechazado")).all()
    assert notes and all(contractor_answers.rejection_still_open(db, n.data) for n in notes)


def test_withdrawn_files_rows_are_gone(db, org, login_as):
    g, cid = _two_files(org, login_as)
    fid = _files(g, cid)[0]["id"]
    g.delete(f"{BASE}/archivos/{fid}")
    db.expire_all()
    assert db.get(ContractorFile, fid) is None


# ---------- casos de la revisión de dominio ----------


def test_requirement_that_stopped_applying_is_not_withdrawn(db, org, login_as, storage_dir):
    """Con 5 trabajadores aplica el Monitor de SSO; con 10 deja de aplicar: lo que no aplica no se toca (409)."""
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _answer(g, cid, "sso.monitor", "na", nota="Prueba").status_code == 200
    sid = _req(g.get(f"{BASE}/{cid}").json(), "sso.monitor")["envio"]["id"]
    assert _upload(g, cid, KEY).status_code == 201
    fid = _files(g, cid)[0]["id"]
    assert g.patch(f"{BASE}/{cid}", json={"trabajadores_asignados": 12}).status_code == 200
    assert g.post(f"{BASE}/envios/{sid}/retirar").status_code == 409
    # el RTU sigue aplicando: ese sí se quita
    assert g.delete(f"{BASE}/archivos/{fid}").status_code == 200


def test_inactive_contractor_answer_is_not_withdrawn(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _answer(g, cid, "ambiental.licencia", "na", nota="Prueba").status_code == 200
    sid = _req(g.get(f"{BASE}/{cid}").json(), "ambiental.licencia")["envio"]["id"]
    assert login_as(org["coord"]).post(f"{BASE}/{cid}/desactivar").status_code == 200
    assert g.post(f"{BASE}/envios/{sid}/retirar").status_code == 409


def test_a_reviewer_gets_403_before_any_state_check(db, org, login_as):
    """Quien solo revisa no quita nada: 403 aunque el envío ya no esté por revisar (no se filtra su estado)."""
    g, cid = _two_files(org, login_as)
    sid = _req(g.get(f"{BASE}/{cid}").json(), KEY)["envio"]["id"]
    fid = _files(g, cid)[0]["id"]
    rev = login_as(org["rev_legal"])
    assert rev.post(f"{BASE}/envios/{sid}/aceptar").status_code == 200
    assert rev.delete(f"{BASE}/archivos/{fid}").status_code == 403
    assert rev.post(f"{BASE}/envios/{sid}/retirar").status_code == 403


def test_inbox_and_pending_count_drop_after_withdrawing(db, org, login_as):
    g, cid = _two_files(org, login_as)
    rev = login_as(org["rev_legal"])
    assert len(rev.get(f"{BASE}/por-revisar").json()) == 1
    assert contractor_answers.pending_count_for(db, org["rev_legal"]) == 1
    for x in _files(g, cid):
        g.delete(f"{BASE}/archivos/{x['id']}")
    assert rev.get(f"{BASE}/por-revisar").json() == []
    db.expire_all()
    assert contractor_answers.pending_count_for(db, org["rev_legal"]) == 0


def test_withdrawing_a_renewal_goes_back_to_the_accepted_no_and_leaves_its_commitment(db, org, login_as):
    """Un «No» aceptado (con compromiso abierto) admite un «Sí» nuevo; si ese «Sí» se quita, el requisito vuelve al
    «No» aceptado y la acción del compromiso no cambia."""
    from app.models import Action, ContractorCommitment

    coord = login_as(org["coord"])
    r = coord.put(f"{BASE}/compromisos/responsable", json={"usuario_id": org["gestora"].id})
    assert r.status_code == 200, r.text
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _answer(g, cid, "legal.patente", "no", compromiso="2027-01-31").status_code == 200
    no_id = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    assert login_as(org["rev_legal"]).post(f"{BASE}/envios/{no_id}/aceptar").status_code == 200
    db.expire_all()
    (action,) = db.scalars(select(Action).join(ContractorCommitment)).all()
    before = (action.status, action.due_date, action.progress_pct)
    audits_before = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.entity == "action"))

    assert _upload(g, cid, "legal.patente").status_code == 201
    fid = _files(g, cid, "legal.patente")[0]["id"]
    r = g.delete(f"{BASE}/archivos/{fid}")
    assert r.status_code == 200, r.text
    req = _req(r.json(), "legal.patente")
    assert (req["envio"]["id"], req["envio"]["estado"]) == (no_id, "aceptado")
    db.expire_all()
    action = db.get(Action, action.id)
    assert (action.status, action.due_date, action.progress_pct) == before
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.entity == "action")) == audits_before


# ---------- dominio puro ----------


def test_withdrawn_state_counts_as_missing_and_exports_as_missing():
    from app.domain import contractor_export as ex

    ficha = q.Ficha(workers_assigned=5, activity_scope="servicio_general")
    ev = q.evaluate(ficha, {KEY: q.State(q.Answer.SI, q.Review.RETIRADA)}, today=TODAY)
    assert "Constancia RTU" in ev.to_request and "Constancia RTU" in ev.missing
    assert ex.requirement_cell(q.Applies.YES, q.Review.RETIRADA, q.Answer.SI, None, None) == "Falta"
    assert ex.REVIEW_LABEL[q.Review.RETIRADA] == "Retirado"

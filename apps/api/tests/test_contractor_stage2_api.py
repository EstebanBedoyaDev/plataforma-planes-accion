"""Contratistas, etapa 2 (decisiones 2026-12-08; reglas-negocio §11.5–§11.6): reabrir un requisito aceptado, «Por
revisar» de la ficha según quién revisa y «Vence el» de los documentos. Datos ficticios (@example.com)."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.cli import fake_files
from app.domain import contractor_questionnaire as q
from app.models import AuditLog, ContractorSubmission
from tests import factories as f
from tests.test_contractor_answers_api import BASE, _answer, _create, _flagged, _req, _upload

TODAY = date(2026, 12, 8)

SECRET = "Motivo-confidencial-9931"


@pytest.fixture
def org(db, fixed_today):
    fixed_today(TODAY)
    return {
        "admin": f.user(db, "admin"),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "gestora": _flagged(db, f.user(db, "usuario", name="Gestora Ficticia"), manager=True),
        "rev_legal": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("legal",)),
        "rev_sso": _flagged(db, f.user(db, "usuario"), reviewer=True, topics=("sso",)),
    }


def _accepted(org, login_as, key="legal.rtu", **upload):
    g = login_as(org["gestora"])
    cid = _create(g)
    sid = _upload(g, cid, key, **upload).json() and _req(g.get(f"{BASE}/{cid}").json(), key)["envio"]["id"]
    assert login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 200
    return cid, sid


# ---------- reabrir ----------


@pytest.mark.parametrize("who", ["coord", "admin"])
def test_approver_reopens_accepted_with_reason(db, org, login_as, who):
    cid, sid = _accepted(org, login_as)
    c = login_as(org[who])
    r = c.post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": SECRET})
    assert r.status_code == 200, r.text
    assert (r.json()["estado"], r.json()["motivo_reapertura"]) == ("reabierta", SECRET)
    detail = c.get(f"{BASE}/{cid}").json()
    req = _req(detail, "legal.rtu")
    assert req["envio"]["estado"] == "reabierta" and not req["reabrible"]
    assert "Constancia RTU" in detail["faltantes"]  # vuelve a «falta»: se pide de nuevo
    (log,) = db.scalars(select(AuditLog).where(AuditLog.entity == "contractor_submission", AuditLog.event == "reopen"))
    assert log.diff == {"status": ["aceptado", "reabierta"], "requisito": "legal.rtu"}
    assert SECRET not in str(log.diff)  # el motivo solo en su fila


def test_reopen_requires_reason(db, org, login_as):
    _, sid = _accepted(org, login_as)
    r = login_as(org["coord"]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "  "})
    assert r.status_code == 422


@pytest.mark.parametrize("who", ["gestora", "rev_legal"])
def test_only_approver_reopens(db, org, login_as, who):
    _, sid = _accepted(org, login_as)
    assert login_as(org[who]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "x"}).status_code == 403


def test_nobody_reopens_what_they_uploaded(db, org, login_as):
    c = login_as(org["coord"])
    cid = _create(c)
    _upload(c, cid, "legal.rtu")
    sid = _req(c.get(f"{BASE}/{cid}").json(), "legal.rtu")["envio"]["id"]
    assert login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar").status_code == 200
    assert not _req(c.get(f"{BASE}/{cid}").json(), "legal.rtu")["reabrible"]
    assert c.post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "x"}).status_code == 403
    assert login_as(org["coord2"]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "x"}).status_code == 200


def test_only_accepted_is_reopened(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    _upload(g, cid, "legal.rtu")
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.rtu")["envio"]["id"]
    assert login_as(org["coord"]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "x"}).status_code == 409


def test_reopened_can_be_answered_again_but_same_file_is_rejected(db, org, login_as):
    cid, sid = _accepted(org, login_as)
    login_as(org["coord"]).post(f"{BASE}/envios/{sid}/reabrir", json={"motivo": "x"})
    g = login_as(org["gestora"])
    assert _upload(g, cid, "legal.rtu").status_code == 409  # el mismo archivo (sha256), como en un rechazado
    assert _answer(g, cid, "legal.rtu", "no", compromiso="2027-01-15").status_code == 200
    latest = db.scalars(select(ContractorSubmission).order_by(ContractorSubmission.id.desc())).first()
    assert latest.answer == "no" and db.get(ContractorSubmission, sid).status == "reabierta"  # queda en el historial


# ---------- «Por revisar» de la ficha ----------


def test_only_reviewer_sees_own_reviews_flag(db, org, login_as):
    cid = _create(login_as(org["gestora"]))
    assert login_as(org["rev_sso"]).get(f"{BASE}/{cid}").json()["cuestionario"]["por_revisar_propios"] is True
    for who in ("gestora", "coord", "admin"):
        assert login_as(org[who]).get(f"{BASE}/{cid}").json()["cuestionario"]["por_revisar_propios"] is False


# ---------- «Vence el» ----------


def _upload_exp(client, cid, key, vence, data=None):
    return client.post(
        f"{BASE}/{cid}/requisitos/{key}/archivos",
        files={"archivo": ("documento.pdf", data or fake_files.pdf(), "application/pdf")},
        data={"vence": vence},
    )


def test_upload_with_expiry_and_accept_corrects_it(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _upload_exp(g, cid, "legal.patente", (TODAY + timedelta(days=60)).isoformat()).status_code == 201
    s = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]
    assert s["vence"] == (TODAY + timedelta(days=60)).isoformat()
    new = (TODAY + timedelta(days=20)).isoformat()
    r = login_as(org["rev_legal"]).post(f"{BASE}/envios/{s['id']}/aceptar", json={"vence": new})
    assert r.status_code == 200 and r.json()["vence"] == new
    detail = g.get(f"{BASE}/{cid}").json()
    assert _req(detail, "legal.patente")["vencimiento"] == "vence_pronto"
    assert detail["documentos_por_vencer"] == 1 and detail["documentos_vencidos"] == 0
    diffs = [
        a.diff
        for a in db.scalars(select(AuditLog).where(AuditLog.entity == "contractor_submission"))
        if "expires_on" in a.diff
    ]
    assert [d["expires_on"][1] for d in diffs] == [(TODAY + timedelta(days=60)).isoformat(), new]


def test_expiry_cannot_be_in_the_past(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    r = _upload_exp(g, cid, "legal.patente", (TODAY - timedelta(days=1)).isoformat())
    assert r.status_code == 422 and "anterior a hoy" in r.text


def test_expired_document_counts_as_missing(db, org, login_as, fixed_today):
    g = login_as(org["gestora"])
    cid = _create(g)
    _upload_exp(g, cid, "legal.patente", (TODAY + timedelta(days=5)).isoformat())
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar")
    before = g.get(f"{BASE}/{cid}").json()
    fixed_today(TODAY + timedelta(days=6))
    after = g.get(f"{BASE}/{cid}").json()
    assert after["chequeados"] == before["chequeados"] - 1
    assert _req(after, "legal.patente")["vencimiento"] == "vencido"
    assert after["documentos_vencidos"] == 1 and "Patente de comercio" in after["faltantes"]
    (row,) = [x for x in g.get(BASE).json() if x["id"] == cid]
    assert row["documentos_vencidos"] == 1


def test_only_yes_takes_expiry_at_accept(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    _answer(g, cid, "legal.patente", "no", compromiso="2027-01-15")
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    r = login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar", json={"vence": "2027-02-01"})
    assert r.status_code == 422
    assert db.get(ContractorSubmission, sid).status == q.Review.POR_REVISAR


def test_expiry_today_is_valid_and_still_counts(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    assert _upload_exp(g, cid, "legal.patente", TODAY.isoformat()).status_code == 201
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    r = login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar", json={"vence": TODAY.isoformat()})
    assert r.status_code == 200
    detail = g.get(f"{BASE}/{cid}").json()
    assert _req(detail, "legal.patente")["vencimiento"] == "vence_pronto"  # el día del vencimiento aún vale
    assert "Patente de comercio" not in detail["faltantes"]


def test_accept_keeps_a_past_expiry_set_at_upload(db, org, login_as, fixed_today):
    """La fecha que se indicó al subir puede pasar mientras espera: aceptar sin cambiarla no falla (queda vencido)."""
    g = login_as(org["gestora"])
    cid = _create(g)
    _upload_exp(g, cid, "legal.patente", (TODAY + timedelta(days=1)).isoformat())
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    fixed_today(TODAY + timedelta(days=3))
    rev = login_as(org["rev_legal"])
    same = (TODAY + timedelta(days=1)).isoformat()
    assert rev.post(f"{BASE}/envios/{sid}/aceptar", json={"vence": same}).status_code == 200
    assert _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["vencimiento"] == "vencido"


def test_accept_rejects_a_new_past_expiry(db, org, login_as):
    g = login_as(org["gestora"])
    cid = _create(g)
    _upload(g, cid, "legal.patente")
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    r = login_as(org["rev_legal"]).post(
        f"{BASE}/envios/{sid}/aceptar", json={"vence": (TODAY - timedelta(days=1)).isoformat()}
    )
    assert r.status_code == 422


@pytest.mark.parametrize("days,renewable", [(-1, True), (30, True), (31, False)])
def test_expiring_or_expired_accepted_can_be_renewed(db, org, login_as, fixed_today, days, renewable):
    g = login_as(org["gestora"])
    cid = _create(g)
    _upload_exp(g, cid, "legal.patente", (TODAY + timedelta(days=40)).isoformat())
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar")
    fixed_today(TODAY + timedelta(days=40 - days))
    g = login_as(org["gestora"])
    assert _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["respondible"] is renewable
    r = _upload_exp(
        g, cid, "legal.patente", (TODAY + timedelta(days=400)).isoformat(), data=fake_files.pdf("Patente renovada")
    )
    assert r.status_code == (201 if renewable else 409), r.text
    if renewable:
        new = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]
        assert new["id"] != sid and new["estado"] == "por_revisar"
        assert db.get(ContractorSubmission, sid).status == "aceptado"  # queda en el historial


def test_renewal_rejects_the_same_file(db, org, login_as, fixed_today):
    g = login_as(org["gestora"])
    cid = _create(g)
    _upload_exp(g, cid, "legal.patente", (TODAY + timedelta(days=5)).isoformat())
    sid = _req(g.get(f"{BASE}/{cid}").json(), "legal.patente")["envio"]["id"]
    login_as(org["rev_legal"]).post(f"{BASE}/envios/{sid}/aceptar")
    g = login_as(org["gestora"])
    assert _upload_exp(g, cid, "legal.patente", (TODAY + timedelta(days=300)).isoformat()).status_code == 409

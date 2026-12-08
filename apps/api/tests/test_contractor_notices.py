"""Avisos de contratistas (reglas-negocio §11.8): «documentos por revisar» (job diario) y «documento rechazado»
(evento). Solo conteos y enlaces: nunca el nombre del contratista, del requisito ni los textos. SMTP falso."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.config import Settings
from app.domain import contractor_questionnaire as q
from app.mailer import SmtpSender
from app.models import ContractorSubmission, ContractorTopicReviewer, Notification
from app.services import alerts, notifications
from app.services import contractor_answers as svc
from app.services import contractors as contractors_svc
from tests import factories as f

TODAY = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 14, 0, tzinfo=UTC).replace(tzinfo=None)
SECRET_NAME = "Contratista Distintivo 4471"
SECRET_NOTE = "NOTA-DISTINTIVA-9902"


def _settings() -> Settings:
    return Settings(_env_file=None, secret_key="k" * 40)


def _run(db, today=TODAY):
    settings = _settings()
    with SmtpSender(settings) as sender:
        return alerts.run(
            db, sender, settings, today=today, now=NOW, generate_today=True, simulate=False, clock=lambda: NOW
        )


def _reviewer(db, *topics, role="usuario"):
    u = f.user(db, role)
    u.contractor_reviewer = role == "usuario"
    for t in topics:
        db.add(ContractorTopicReviewer(topic=t, user_id=u.id))
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture
def org(db):
    gestora = f.user(db, "usuario", name="Gestora Ficticia")
    gestora.contractor_manager = True
    db.commit()
    c = contractors_svc.create(
        db,
        gestora,
        {"name": SECRET_NAME, "workers_assigned": 5, "activity_scope": "servicio_general"},
        ["transporte_fruta"],
    )
    return {
        "gestora": gestora,
        "contractor": c,
        "rev_legal": _reviewer(db, "legal"),
        "rev_sso": _reviewer(db, "sso"),
        "coord_asignado": _reviewer(db, "legal", role="coordinador_planta"),
        "coord": f.user(db, "coordinador_planta"),
        "admin": _reviewer(db, "legal", role="admin"),
    }


def _answer(db, org, key, who="gestora"):
    return svc.answer(
        db, org[who], org["contractor"].id, key, answer=q.Answer.NA, commitment=None, note=SECRET_NOTE, today=TODAY
    )


def _notes(db, kind) -> list[Notification]:
    db.expire_all()
    return list(db.scalars(select(Notification).where(Notification.kind == kind).order_by(Notification.id)))


def _bodies(smtp) -> str:
    out = []
    for m in smtp.messages:
        out.append(m["Subject"])
        out += [part.get_content() for part in m.walk() if part.get_content_maintype() == "text"]
    return "\n".join(out)


def test_daily_pending_notice_goes_to_assigned_reviewers_only(db, org, smtp):
    _answer(db, org, "legal.patente")
    _answer(db, org, "legal.rtu")
    _run(db)
    notes = _notes(db, "contratistas_por_revisar")
    users = {n.user_id for n in notes}
    # Revisor Legal y coordinador asignado a Legal; nunca el admin, ni el revisor de SSO (0), ni el coordinador sin tema
    assert users == {org["rev_legal"].id, org["coord_asignado"].id}
    assert all(n.data == {"documentos": 2} and n.for_date == TODAY for n in notes)
    assert all(n.email_status == "enviado" for n in notes)
    assert notifications.link(notes[0]) == "/contratistas/revisar"
    body = _bodies(smtp)
    assert "Tienes 2 documentos por revisar" in body and "/contratistas/revisar" in body
    assert SECRET_NAME not in body and SECRET_NOTE not in body and "Patente" not in body


def test_one_per_reviewer_and_day(db, org, smtp):
    _answer(db, org, "legal.patente")
    _run(db)
    _run(db)
    assert len(_notes(db, "contratistas_por_revisar")) == 2


def test_own_submissions_do_not_count(db, org, smtp):
    _answer(db, org, "legal.patente", who="coord_asignado")
    _run(db)
    assert {n.user_id for n in _notes(db, "contratistas_por_revisar")} == {org["rev_legal"].id}


def test_discarded_if_everything_was_reviewed_before_sending(db, org, smtp, monkeypatch):
    s = _answer(db, org, "legal.patente")
    monkeypatch.setattr(alerts, "send_pending", lambda *a, **k: None)  # solo genera
    alerts.generate(db, today=TODAY, now=NOW)
    svc.review(db, org["rev_legal"], s.id, accept=True)
    monkeypatch.undo()
    _run(db)
    assert {n.email_status for n in _notes(db, "contratistas_por_revisar")} == {"descartado"}
    assert smtp.messages == []


def test_rejection_notifies_managers_without_names(db, org, smtp):
    s = _answer(db, org, "sso.epp")
    svc.review(db, org["rev_sso"], s.id, accept=False, comment="Motivo secreto")
    (n,) = _notes(db, "contratista_rechazado")
    assert n.user_id == org["gestora"].id
    assert notifications.link(n) == f"/contratistas/{org['contractor'].id}"
    _run(db)
    body = _bodies(smtp)
    assert "Documento de contratista rechazado" in body and f"/contratistas/{org['contractor'].id}" in body
    assert SECRET_NAME not in body and "Motivo secreto" not in body and "EPP" not in body


def test_rejection_notice_is_discarded_once_answered_again(db, org, smtp):
    s = _answer(db, org, "sso.epp")
    svc.review(db, org["rev_sso"], s.id, accept=False, comment="Ilegible")
    _answer(db, org, "sso.epp")
    _run(db)
    (n,) = _notes(db, "contratista_rechazado")
    assert n.email_status == "descartado"
    rows = db.scalars(select(ContractorSubmission.status).order_by(ContractorSubmission.id)).all()
    assert rows == ["rechazado", "por_revisar"]  # el rechazado no se reemplaza: queda en el historial


def test_rejection_notice_is_discarded_if_inactive_or_no_longer_a_manager(db, org, smtp):
    other = f.user(db, "usuario")
    other.contractor_manager = True
    db.commit()
    s = _answer(db, org, "sso.epp")
    svc.review(db, org["rev_sso"], s.id, accept=False, comment="Ilegible")
    other.contractor_manager = False
    db.commit()
    _run(db)
    by_user = {n.user_id: n.email_status for n in _notes(db, "contratista_rechazado")}
    assert by_user == {org["gestora"].id: "enviado", other.id: "descartado"}

    s2 = _answer(db, org, "sso.capacitacion")
    svc.review(db, org["rev_sso"], s2.id, accept=False, comment="Ilegible")
    org["contractor"].active = False
    db.commit()
    _run(db, today=date(2026, 12, 8))
    latest = [n for n in _notes(db, "contratista_rechazado") if n.data["envio_id"] == s2.id]
    assert {n.email_status for n in latest} == {"descartado"}


def test_admin_manager_flag_never_gets_rejection_notices(db, org):
    admin = org["admin"]
    admin.contractor_manager = True  # no debería pasar (al ser admin se quitan las marcas), pero no depende de eso
    db.commit()
    s = _answer(db, org, "sso.epp")
    svc.review(db, org["rev_sso"], s.id, accept=False, comment="Ilegible")
    assert admin.id not in {n.user_id for n in _notes(db, "contratista_rechazado")}

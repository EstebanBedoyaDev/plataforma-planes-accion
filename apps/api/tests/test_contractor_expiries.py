"""Avisos de vencimiento de contratistas (etapa 2, 2026-12-08; reglas-negocio §11.8): contrato vigente 30 días antes
y el día que vence, documento aceptado 30 días antes de su «Vence el». A los gestores activos, nunca al admin; solo
fechas y enlaces, sin el nombre del contratista. SMTP falso."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.domain import contractor_questionnaire as q
from app.domain.alerts import NoticeKind, contract_notice, document_notice
from app.models import ContractorContract, ContractorSubmission, Notification
from app.services import contractors as contractors_svc
from tests import factories as f
from tests.test_contractor_notices import SECRET_NAME, _bodies, _run

TODAY = date(2026, 12, 8)
NOW = datetime(2026, 12, 8, 14, 0, tzinfo=UTC).replace(tzinfo=None)


@pytest.mark.parametrize(
    "days,kind",
    [
        (31, None),
        (30, NoticeKind.CONTRATO_POR_VENCER),
        (1, NoticeKind.CONTRATO_POR_VENCER),
        (0, NoticeKind.CONTRATO_VENCE_HOY),
        (-1, None),
    ],
)
def test_contract_notice_edges(days, kind):
    assert contract_notice(TODAY + timedelta(days=days), TODAY) is kind


@pytest.mark.parametrize(
    "days,kind", [(31, None), (30, NoticeKind.DOCUMENTO_POR_VENCER), (0, NoticeKind.DOCUMENTO_POR_VENCER), (-1, None)]
)
def test_document_notice_edges(days, kind):
    assert document_notice(TODAY + timedelta(days=days), TODAY) is kind
    assert document_notice(None, TODAY) is None


def _manager(db, name="Gestora Ficticia", active=True):
    u = f.user(db, "usuario", name=name)
    u.contractor_manager, u.active = True, active
    db.commit()
    return u


@pytest.fixture
def org(db):
    gestora = _manager(db)
    c = contractors_svc.create(
        db, gestora, {"name": SECRET_NAME, "workers_assigned": 5, "activity_scope": "servicio_general"}, ["riego"]
    )
    admin = f.user(db, "admin")
    admin.contractor_manager = True  # aunque tuviera la marca, el admin nunca recibe avisos
    db.commit()
    return {
        "gestora": gestora,
        "gestor2": _manager(db, "Gestor Ficticio"),
        "contractor": c,
        "admin": admin,
        "inactivo": _manager(db, "Gestor Inactivo", active=False),
        "coord": f.user(db, "coordinador_planta"),
    }


def _contract(db, org, end, start=date(2026, 1, 1)):
    k = ContractorContract(
        contractor_id=org["contractor"].id,
        number="C-1",
        start_date=start,
        end_date=end,
        file_name="c.pdf",
        storage_key=str(uuid.uuid4()),
        mime_type="application/pdf",
        size_bytes=1,
        sha256="0" * 64,
        uploaded_by=org["gestora"].id,
        uploaded_at=NOW,
    )
    db.add(k)
    db.commit()
    db.expire_all()
    return k


def _doc(db, org, expires_on, key="legal.patente", status="aceptado"):
    s = ContractorSubmission(
        contractor_id=org["contractor"].id,
        requirement_key=key,
        answer="si",
        status=status,
        submitted_by=org["gestora"].id,
        submitted_at=NOW,
        expires_on=expires_on,
    )
    db.add(s)
    db.commit()
    return s


def _notes(db) -> list[Notification]:
    db.expire_all()
    kinds = [
        k.value
        for k in (NoticeKind.CONTRATO_POR_VENCER, NoticeKind.CONTRATO_VENCE_HOY, NoticeKind.DOCUMENTO_POR_VENCER)
    ]
    return list(db.scalars(select(Notification).where(Notification.kind.in_(kinds)).order_by(Notification.id)))


def test_contract_30_days_goes_to_active_managers_only_with_dates_and_links(db, org, smtp):
    k = _contract(db, org, TODAY + timedelta(days=30))
    _run(db, TODAY)
    notes = _notes(db)
    assert {n.user_id for n in notes} == {org["gestora"].id, org["gestor2"].id}
    assert all(
        n.kind == "contrato_por_vencer"
        and n.data == {"contratista_id": org["contractor"].id, "contrato_id": k.id, "fin": "2027-01-07"}
        for n in notes
    )
    body = _bodies(smtp)
    assert "07/01/2027" in body and f"/contratistas/{org['contractor'].id}" in body
    assert SECRET_NAME not in body


def test_contract_is_notified_once_and_again_on_its_last_day(db, org, smtp):
    _contract(db, org, TODAY + timedelta(days=3))
    _run(db, TODAY)
    _run(db, TODAY + timedelta(days=1))
    assert [n.kind for n in _notes(db)] == ["contrato_por_vencer"] * 2  # uno por gestor, sin repetir
    _run(db, TODAY + timedelta(days=3))
    assert sorted(n.kind for n in _notes(db)).count("contrato_vence_hoy") == 2


def test_only_the_current_contract_counts(db, org, smtp):
    _contract(db, org, TODAY + timedelta(days=10), start=date(2026, 1, 1))
    _contract(db, org, TODAY + timedelta(days=400), start=date(2026, 6, 1))  # renovado: el vigente vence en 400 días
    _run(db, TODAY)
    assert _notes(db) == []


def test_inactive_contractor_gets_no_notices(db, org, smtp):
    _contract(db, org, TODAY + timedelta(days=10))
    _doc(db, org, TODAY + timedelta(days=10))
    contractors_svc.set_active(db, org["gestora"], org["contractor"], False, today=TODAY)
    _run(db, TODAY)
    assert _notes(db) == []


def test_document_expiring_notifies_and_is_discarded_if_reopened(db, org, smtp, monkeypatch):
    from app.services import alerts

    s = _doc(db, org, TODAY + timedelta(days=30))
    _doc(db, org, TODAY + timedelta(days=10), key="legal.rtu", status="por_revisar")  # no aceptado: no avisa
    # Solo el parche de send_pending: monkeypatch.undo() también quitaría el SMTP falso (fixture autouse `smtp`)
    with monkeypatch.context() as m:
        m.setattr(alerts, "send_pending", lambda *a, **k: None)  # solo genera
        alerts.generate(db, today=TODAY, now=NOW)
    notes = _notes(db)
    assert len(notes) == 2 and all(n.kind == "documento_por_vencer" and n.data["envio_id"] == s.id for n in notes)
    s.status = q.Review.REABIERTA.value
    db.commit()
    _run(db, TODAY)
    assert {n.email_status for n in _notes(db)} == {"descartado"}
    # Solo sale el aviso de «por revisar» del documento no aceptado; ninguno de vencimiento
    sent = db.scalars(select(Notification.kind).where(Notification.email_status == "enviado")).all()
    assert sent == ["contratistas_por_revisar"] and len(smtp.messages) == 1


def test_manager_who_loses_the_flag_is_discarded(db, org, smtp, monkeypatch):
    from app.services import alerts

    _contract(db, org, TODAY + timedelta(days=5))
    # Solo el parche de send_pending: monkeypatch.undo() también quitaría el SMTP falso (fixture autouse `smtp`)
    with monkeypatch.context() as m:
        m.setattr(alerts, "send_pending", lambda *a, **k: None)
        alerts.generate(db, today=TODAY, now=NOW)
    org["gestor2"].contractor_manager = False
    db.commit()
    _run(db, TODAY)
    by_user = {n.user_id: n.email_status for n in _notes(db)}
    assert by_user == {org["gestora"].id: "enviado", org["gestor2"].id: "descartado"}
    assert [m["To"] for m in smtp.messages] == [org["gestora"].email]  # por el SMTP falso, nunca uno real


def test_document_expiring_today_is_notified_by_the_job(db, org, smtp):
    s = _doc(db, org, TODAY)
    _run(db, TODAY)
    notes = _notes(db)
    assert {n.kind for n in notes} == {"documento_por_vencer"} and {n.data["envio_id"] for n in notes} == {s.id}
    _run(db, TODAY)
    assert len(_notes(db)) == len(notes)  # sin duplicados

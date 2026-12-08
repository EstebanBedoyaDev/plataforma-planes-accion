"""Vencimientos de contratistas (etapa 2, decisión del cliente 2026-12-08; reglas-negocio §11.8): avisos del job a los
gestores 30 días antes del fin del contrato vigente y el día que vence, y 30 días antes del «Vence el» de un documento
aceptado. Solo ids, fechas y enlaces: nunca el nombre del contratista ni del documento. Sin commit (los llama la
generación diaria del job, que confirma y audita).
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import contractor_questionnaire as q
from app.domain.alerts import (
    EXPIRY_KINDS,
    EXPIRY_WARNING_DAYS,
    NoticeKind,
    contract_notice,
    document_notice,
    expiry_dedupe_key,
)
from app.models import Contractor, ContractorContract, ContractorSubmission, Notification, User
from app.services import contractor_answers, notifications


def _current_contract(c: Contractor) -> ContractorContract | None:
    return c.contracts[0] if c.contracts else None  # vigente = inicio más reciente (§11.3)


def generate(db: Session, today: date) -> int:
    """Un aviso por gestor activo (nunca el admin) y contrato o documento que entra en su ventana."""
    managers = contractor_answers.active_managers(db)
    if not managers:
        return 0
    # Un aviso repetido solo pudo nacer dentro de la ventana de 30 días de su misma fecha: basta con lo reciente
    since = today - timedelta(days=EXPIRY_WARNING_DAYS + 1)
    existing = set(
        db.scalars(
            select(Notification.dedupe_key).where(
                Notification.kind.in_([k.value for k in EXPIRY_KINDS]), Notification.for_date >= since
            )
        )
    )
    contractors = list(db.scalars(select(Contractor).where(Contractor.active.is_(True)).order_by(Contractor.id)))
    latest = contractor_answers.latest_by_contractor(db, [c.id for c in contractors])
    due: list[tuple[NoticeKind, int, date, dict]] = []
    for c in contractors:
        k = _current_contract(c)
        if k is not None and (kind := contract_notice(k.end_date, today)) is not None:
            due.append(
                (kind, k.id, k.end_date, {"contratista_id": c.id, "contrato_id": k.id, "fin": k.end_date.isoformat()})
            )
        ficha, template = contractor_answers.ficha_of(c), contractor_answers.template_of(c)
        for key, s in latest.get(c.id, {}).items():
            r = template.by_key.get(key)
            if s.status != q.Review.ACEPTADO or r is None or q.applicable(r, ficha) is not q.Applies.YES:
                continue
            if (kind := document_notice(s.expires_on, today)) is not None:
                due.append(
                    (
                        kind,
                        s.id,
                        s.expires_on,
                        {"contratista_id": c.id, "envio_id": s.id, "vence": s.expires_on.isoformat()},
                    )
                )
    created = 0
    for user in managers:
        for kind, ref, on, data in due:
            key = expiry_dedupe_key(user.id, kind, ref, on)
            if key in existing:
                continue
            if notifications.add(db, recipient=user, kind=kind, dedupe_key=key, for_date=today, data=data):
                existing.add(key)
                created += 1
    return created


def still_valid(db: Session, user: User, n: Notification) -> bool:
    """Antes de enviar (§5.2): el destinatario sigue siendo gestor, el contratista sigue activo y el contrato sigue
    siendo el vigente con el mismo fin, o el documento sigue aceptado, es el último de su requisito, aplica y vence en
    la misma fecha."""
    if not user.contractor_manager:
        return False
    data = n.data or {}
    c = db.get(Contractor, data.get("contratista_id"))
    if c is None or not c.active:
        return False
    if n.kind in (NoticeKind.CONTRATO_POR_VENCER, NoticeKind.CONTRATO_VENCE_HOY):
        k = _current_contract(c)
        return k is not None and k.id == data.get("contrato_id") and k.end_date.isoformat() == data.get("fin")
    s = db.get(ContractorSubmission, data.get("envio_id"))
    if s is None or s.status != q.Review.ACEPTADO or s.expires_on is None:
        return False
    current = contractor_answers.latest_by_contractor(db, [c.id]).get(c.id, {}).get(s.requirement_key)
    r = contractor_answers.template_of(c).by_key.get(s.requirement_key)
    return (
        current is not None
        and current.id == s.id
        and r is not None
        and q.applicable(r, contractor_answers.ficha_of(c)) is q.Applies.YES
        and s.expires_on.isoformat() == data.get("vence")
    )


def notice_date(n: Notification) -> date | None:
    """La fecha del aviso (fin del contrato o vencimiento del documento) para el correo y la campana."""
    raw = (n.data or {}).get("fin") or (n.data or {}).get("vence")
    return date.fromisoformat(raw) if raw else None

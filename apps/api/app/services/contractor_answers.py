"""Cuestionario de los contratistas (docs/reglas-negocio.md §11.5–§11.8): responder, subir documentos, revisar,
bandeja «Por revisar» y resumen.

- Responde y sube quien edita contratistas (aprobadores y gestores), en contratistas activos y requisitos que
  aplican. Un envío aceptado no se cambia (etapa 1); uno por revisar se reemplaza (queda `reemplazada`).
- «Sí» con archivos: el primero crea el envío y los siguientes se suman mientras siga por revisar (máx.
  `MAX_FILES`). El mismo archivo (sha256) se rechaza solo dentro del mismo requisito: puede servir para varios.
  Orden archivo → BD, como las evidencias: si algo falla, `Staged` borra el archivo.
- Revisa quien revisa el tema (`can_review_submission`), nunca quien envió o subió alguno de sus archivos. Rechazar
  exige motivo y avisa a los gestores en la misma transacción.
- Etapa 2 (2026-12-08): el Aprobador reabre un aceptado con motivo (`reabierta`, vuelve a «falta»); «Vence el»
  opcional al subir o al aceptar un «Sí» (aceptado y vencido cuenta como «falta», calculado con `today`).
- audit_log: requisito, respuesta, estado, vencimiento, tipo, tamaño y sha256; nunca el nombre del archivo ni los
  textos libres (explicación, observación, motivos), que quedan en su fila.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import storage
from app.config import get_settings, utcnow
from app.domain import contractor_questionnaire as q
from app.domain import permissions as p
from app.domain.alerts import NoticeKind, event_dedupe_key
from app.domain.contractors import Category, Topic
from app.file_types import EVIDENCE_KINDS, MIME, safe_display_name
from app.models import Contractor, ContractorCategory, ContractorFile, ContractorSubmission, User
from app.services import audit, contractor_commitments, contractor_reviewers, notifications
from app.services import contractors as contractors_service
from app.services.actors import actor_of
from app.services.errors import Conflict, Forbidden, Invalid, NotFound

MAX_FILES = 10  # archivos por envío
NOT_FOUND = "Requisito no encontrado"
SUBMISSION_NOT_FOUND = "Documento no encontrado"
FILE_NOT_FOUND = "Archivo no encontrado"
FILE_MISSING = "El archivo no está disponible"
DUPLICATE = "Este archivo ya se subió para este requisito"
ACCEPTED = "Este requisito ya está aceptado: no se cambia"
NOT_APPLICABLE = "Este requisito no aplica a este contratista"
UNDETERMINED = "Falta un dato de la ficha para saber si este requisito aplica"
NOT_PENDING = "Este documento ya no está por revisar"


# ---------- lectura ----------


def template_of(c: Contractor) -> q.Template:
    return q.template_for(c.template_code, c.template_version)


def ficha_of(c: Contractor) -> q.Ficha:
    return q.Ficha(
        workers_assigned=c.workers_assigned,
        activity_scope=c.activity_scope,
        legal_name=c.legal_name,
        tax_id=c.tax_id,
        legal_representative=c.legal_representative,
        risk_level=c.risk_level,
    )


def latest_by_contractor(db: Session, ids: Iterable[int]) -> dict[int, dict[str, ContractorSubmission]]:
    """Último envío vigente de cada requisito (los reemplazados nunca son el último)."""
    ids = list(ids)
    out: dict[int, dict[str, ContractorSubmission]] = defaultdict(dict)
    if not ids:
        return out
    rows = db.scalars(
        select(ContractorSubmission)
        .where(
            ContractorSubmission.contractor_id.in_(ids),
            ContractorSubmission.status.not_in(q.SUPERSEDED),
        )
        .order_by(ContractorSubmission.id)
    )
    for s in rows:
        out[s.contractor_id][s.requirement_key] = s
    return out


def _states(latest: dict[str, ContractorSubmission]) -> dict[str, q.State]:
    return {k: q.State(q.Answer(s.answer), q.Review(s.status), s.expires_on) for k, s in latest.items()}


def evaluate(c: Contractor, latest: dict[str, ContractorSubmission], today: date) -> q.Evaluation:
    return q.evaluate(ficha_of(c), _states(latest), template_of(c), today=today)


def evaluations(db: Session, contractors: list[Contractor], today: date) -> dict[int, q.Evaluation]:
    latest = latest_by_contractor(db, [c.id for c in contractors])
    return {c.id: evaluate(c, latest.get(c.id, {}), today) for c in contractors}


def _took_part(s: ContractorSubmission, user_id: int) -> bool:
    return s.submitted_by == user_id or any(f.uploaded_by == user_id for f in s.files)


@dataclass(frozen=True)
class RequirementView:
    requirement: q.Requirement
    applies: q.Applies
    submission: ContractorSubmission | None
    respondible: bool  # puede responder o subir ahora
    revisable: bool  # puede aceptar o rechazar el envío actual
    descargable: bool  # puede ver y descargar sus archivos
    reabrible: bool  # el Aprobador puede reabrirlo (aceptado, contratista activo, requisito que aplica)
    expiry: q.Expiry | None  # aceptado con «Vence el»: vence pronto o vencido
    retirable: bool = False  # respuesta por revisar sin archivo que se puede retirar (fase 11)
    retirable_files: frozenset[int] = frozenset()  # archivos del envío por revisar que se pueden quitar


@dataclass(frozen=True)
class QuestionnaireView:
    template: q.Template
    evaluation: q.Evaluation
    requirements: list[RequirementView]
    # «Por revisar» de la ficha: quien solo revisa (sin gestionar ni aprobar) ve y cuenta solo lo suyo, como su bandeja
    only_own_reviews: bool


def only_own_reviews(a: p.Actor) -> bool:
    return not p.can_edit_contractors(a) and not p.is_approver(a)


def questionnaire(db: Session, actor: User, c: Contractor, today: date) -> QuestionnaireView:
    a = actor_of(actor)
    latest = latest_by_contractor(db, [c.id]).get(c.id, {})
    t = template_of(c)
    ficha = ficha_of(c)
    can_edit = p.can_edit_contractors(a) and c.active
    views = []
    for r in t.requirements:
        applies = q.applicable(r, ficha)
        s = latest.get(r.key)
        pending = s is not None and s.status == q.Review.POR_REVISAR and can_edit and applies is q.Applies.YES
        views.append(
            RequirementView(
                requirement=r,
                applies=applies,
                submission=s,
                respondible=can_edit
                and applies is q.Applies.YES
                and (s is None or s.status != q.Review.ACEPTADO or renewable(s, today)),
                revisable=(
                    s is not None
                    and s.status == q.Review.POR_REVISAR
                    and c.active
                    and applies is q.Applies.YES
                    and p.can_review_submission(a, r.topic, actor_took_part=_took_part(s, actor.id))
                ),
                descargable=p.can_download_requirement_file(a, r.topic),
                reabrible=(
                    s is not None
                    and s.status == q.Review.ACEPTADO
                    and c.active
                    and applies is q.Applies.YES
                    and p.can_reopen_requirement(a, actor_took_part=_took_part(s, actor.id))
                ),
                expiry=q.expiry_of(s.expires_on, today) if s is not None and s.status == q.Review.ACEPTADO else None,
                retirable=pending
                and not s.files
                and p.can_withdraw_requirement(a, actor_is_author=s.submitted_by == actor.id),
                retirable_files=frozenset(
                    f.id
                    for f in (s.files if pending else [])
                    if p.can_withdraw_requirement(a, actor_is_author=f.uploaded_by == actor.id)
                ),
            )
        )
    return QuestionnaireView(
        template=t,
        evaluation=q.evaluate(ficha, _states(latest), t, today=today),
        requirements=views,
        only_own_reviews=only_own_reviews(a),
    )


# ---------- responder ----------


def _requirement(c: Contractor, key: str) -> q.Requirement:
    r = template_of(c).by_key.get(key)
    if r is None:
        raise NotFound(NOT_FOUND)
    return r


def _latest(db: Session, contractor_id: int, key: str, *, lock: bool = True) -> ContractorSubmission | None:
    sel = (
        select(ContractorSubmission)
        .where(
            ContractorSubmission.contractor_id == contractor_id,
            ContractorSubmission.requirement_key == key,
            ContractorSubmission.status.not_in(q.SUPERSEDED),
        )
        .order_by(ContractorSubmission.id.desc())
        .limit(1)
    )
    return db.scalar(sel.with_for_update() if lock else sel)


def renewable(s: ContractorSubmission | None, today: date | None) -> bool:
    """Un aceptado que admite un envío nuevo (el aceptado queda en el historial, 2026-12-08): un «No» con compromiso
    (llega el documento, otra fecha o N/A: §11.10) o un «Sí» cuyo «Vence el» ya pasó o vence en 0–30 días
    (renovación)."""
    if s is None or s.status != q.Review.ACEPTADO:
        return False
    if s.answer == q.Answer.NO:
        return True
    return today is not None and q.expiry_of(s.expires_on, today) is not None


def _check_answerable(
    db: Session, c: Contractor, r: q.Requirement, *, lock: bool = True, today: date | None = None
) -> ContractorSubmission | None:
    """Contratista activo, requisito que aplica y no aceptado todavía (o aceptado que vence: se renueva). Devuelve el
    último envío (con `lock`, bloqueado: solo después del cerrojo del contratista)."""
    contractors_service.ensure_active(c)
    applies = q.applicable(r, ficha_of(c))
    if applies is q.Applies.NO:
        raise Conflict(NOT_APPLICABLE)
    if applies is q.Applies.UNKNOWN:
        raise Conflict(UNDETERMINED)
    latest = _latest(db, c.id, r.key, lock=lock)
    if latest is not None and latest.status == q.Review.ACEPTADO and not renewable(latest, today):
        raise Conflict(ACCEPTED)
    return latest


def _replace(db: Session, actor: User, s: ContractorSubmission) -> None:
    """Un envío nuevo sustituye al que seguía por revisar (un rechazado ya se cerró: no cambia)."""
    if s.status != q.Review.POR_REVISAR:
        return
    s.status = q.Review.REEMPLAZADA
    audit.record(
        db,
        entity="contractor_submission",
        entity_id=s.id,
        event="replace",
        user_id=actor.id,
        diff={"status": [q.Review.POR_REVISAR.value, q.Review.REEMPLAZADA.value]},
    )


def _new_submission(
    db: Session,
    actor: User,
    c: Contractor,
    r: q.Requirement,
    answer: q.Answer,
    *,
    commitment: date | None = None,
    note: str | None = None,
) -> ContractorSubmission:
    s = ContractorSubmission(
        contractor_id=c.id,
        requirement_key=r.key,
        answer=answer.value,
        commitment_date=commitment,
        note=note,
        status=q.Review.POR_REVISAR.value,
        submitted_by=actor.id,
        submitted_at=utcnow(),
    )
    db.add(s)
    db.flush()
    audit.record(
        db,
        entity="contractor_submission",
        entity_id=s.id,
        event="create",
        user_id=actor.id,
        diff={
            "contractor_id": c.id,
            "requisito": r.key,
            "respuesta": answer.value,
            "compromiso": commitment.isoformat() if commitment else None,
            "nota": note is not None,  # el texto queda en su fila, no en el historial
        },
    )
    return s


def _set_expiry(db: Session, actor: User, s: ContractorSubmission, expires_on: date | None) -> None:
    audit.record(
        db,
        entity="contractor_submission",
        entity_id=s.id,
        event="update",
        user_id=actor.id,
        diff={
            "expires_on": [s.expires_on.isoformat() if s.expires_on else None, expires_on.isoformat()],
            "requisito": s.requirement_key,
        },
    )
    s.expires_on = expires_on


def _invalid(e: q.AnswerError) -> Invalid:
    return Invalid(str(e))


def answer(
    db: Session,
    actor: User,
    contractor_id: int,
    key: str,
    *,
    answer: q.Answer,
    commitment: date | None,
    note: str | None,
    today: date,
) -> ContractorSubmission:
    """«No» (con fecha de compromiso), «N/A» (con explicación) o «Sí» sin archivo (con observación). Con commit."""
    contractors_service.ensure_can_edit(actor)
    c = contractors_service.get(db, actor, contractor_id)
    r = _requirement(c, key)
    t = template_of(c)
    try:
        if answer is q.Answer.NO:
            commitment, note = q.validate_no(r, commitment, today=today, cap=t.commitment_cap), None
        else:
            note, commitment = q.validate_note(r, answer, note), None
    except q.AnswerError as e:
        raise _invalid(e) from e
    contractors_service.lock(db, c)
    latest = _check_answerable(db, c, r, today=today)
    if latest is not None:
        _replace(db, actor, latest)
    s = _new_submission(db, actor, c, r, answer, commitment=commitment, note=note)
    db.commit()
    return s


def upload_file(
    db: Session,
    actor: User,
    contractor_id: int,
    key: str,
    src: BinaryIO,
    file_name: str | None,
    *,
    expires_on: date | None = None,
    today: date | None = None,
) -> ContractorSubmission:
    """Un archivo de un «Sí» (la web sube uno por petición). Con commit; el archivo se guarda antes que la fila.
    `expires_on` («Vence el», opcional) va al envío: lo fija el primero y lo corrige uno posterior que lo traiga."""
    contractors_service.ensure_can_edit(actor)
    c = contractors_service.get(db, actor, contractor_id)
    r = _requirement(c, key)
    if q.Answer.SI not in r.answers:
        raise Conflict("Este requisito no admite documentos")
    try:
        expires_on = q.validate_expiry(expires_on, today=today)
    except q.AnswerError as e:
        raise _invalid(e) from e
    _check_answerable(
        db, c, r, lock=False, today=today
    )  # aviso temprano, sin bloqueos: no se guarda lo que no se puede subir
    db.rollback()  # foto nueva: lo que sigue se vuelve a comprobar tras el cerrojo
    settings = get_settings()
    with storage.stage(src, max_bytes=settings.evidence_max_bytes, allowed=EVIDENCE_KINDS) as staged:
        contractors_service.lock(db, c)
        latest = _check_answerable(db, c, r, today=today)
        # Mismo requisito: el envío por revisar y los rechazados (no se reenvía lo rechazado); un envío reemplazado o
        # retirado no cuenta (subir A, cambiar a N/A y volver a «Sí» con A es válido; quitar A y volver a subirlo
        # también).
        same_requirement = select(ContractorSubmission.id).where(
            ContractorSubmission.contractor_id == c.id,
            ContractorSubmission.requirement_key == r.key,
            ContractorSubmission.status.not_in(q.SUPERSEDED),
        )
        dup = db.scalar(
            select(ContractorFile.id).where(
                ContractorFile.submission_id.in_(same_requirement), ContractorFile.sha256 == staged.sha256
            )
        )
        if dup is not None:
            raise Conflict(DUPLICATE)
        if latest is not None and latest.status == q.Review.POR_REVISAR and latest.answer == q.Answer.SI:
            s = latest
            count = db.scalar(select(func.count(ContractorFile.id)).where(ContractorFile.submission_id == s.id))
            if count >= MAX_FILES:
                raise Conflict(f"Este requisito ya tiene {MAX_FILES} archivos por revisar")
        else:
            if latest is not None:
                _replace(db, actor, latest)
            s = _new_submission(db, actor, c, r, q.Answer.SI)
        if expires_on is not None and s.expires_on != expires_on:
            _set_expiry(db, actor, s, expires_on)
        f = ContractorFile(
            submission_id=s.id,
            file_name=safe_display_name(file_name, staged.kind),
            storage_key=staged.key,
            mime_type=MIME[staged.kind],
            size_bytes=staged.size,
            sha256=staged.sha256,
            uploaded_by=actor.id,
            uploaded_at=utcnow(),
        )
        db.add(f)
        db.flush()
        audit.record(
            db,
            entity="contractor_file",
            entity_id=f.id,
            event="create",
            user_id=actor.id,
            diff={"submission_id": s.id, "mime": f.mime_type, "size": f.size_bytes, "sha256": f.sha256},
        )
        db.commit()
        staged.keep()
    db.refresh(s)
    return s


# ---------- revisar ----------


def _submission(db: Session, actor: User, submission_id: int) -> tuple[ContractorSubmission, p.Actor]:
    a = actor_of(actor)
    s = db.get(ContractorSubmission, submission_id)
    if s is None or not p.can_view_contractors(a):
        raise NotFound(SUBMISSION_NOT_FOUND)
    return s, a


def review(
    db: Session,
    actor: User,
    submission_id: int,
    *,
    accept: bool,
    comment: str | None = None,
    expires_on: date | None = None,
    today: date,
) -> ContractorSubmission:
    """Aceptar (requisito chequeado; con «Vence el» opcional si es un «Sí») o rechazar con motivo (avisa a los
    gestores). Con commit."""
    s, a = _submission(db, actor, submission_id)
    contractor_id = s.contractor_id
    r = _requirement(s.contractor, s.requirement_key)
    if not p.can_review_topic(a, r.topic):
        raise Forbidden("No revisas este tema")
    reason = None
    try:
        if not accept:
            reason = q.clean_note(comment, what="el motivo del rechazo")
        if not accept:
            expires_on = None
    except q.AnswerError as e:
        raise _invalid(e) from e
    # Foto nueva con el cerrojo como primera lectura (REPEATABLE READ): así se ven los archivos que otro confirmó
    db.rollback()
    c = contractors_service.lock_id(db, contractor_id)
    s = db.get(ContractorSubmission, submission_id, with_for_update=True)
    contractors_service.ensure_active(c)
    if s.status != q.Review.POR_REVISAR:
        raise Conflict(NOT_PENDING)
    if q.applicable(r, ficha_of(c)) is not q.Applies.YES:
        raise Conflict(NOT_APPLICABLE)  # la ficha cambió: lo que no aplica no se revisa
    uploaders = set(db.scalars(select(ContractorFile.uploaded_by).where(ContractorFile.submission_id == s.id)))
    took_part = s.submitted_by == actor.id or actor.id in uploaders
    if not p.can_review_submission(a, r.topic, actor_took_part=took_part):
        raise Forbidden("Nadie acepta ni rechaza lo que envió o subió")
    if accept and contractor_commitments.open_responsible_id(db, c.id, r.key) == actor.id:
        # aceptar cerraría, cancelaría o reprogramaría su propia acción de compromiso (regla 2, §11.10)
        raise Forbidden("Eres responsable del compromiso de este requisito: lo acepta otro revisor")
    if expires_on is not None and s.answer != q.Answer.SI:
        raise Invalid("Solo un «Sí» lleva fecha de vencimiento")
    if expires_on is not None and expires_on != s.expires_on:
        try:  # solo una fecha nueva se valida: la que se indicó al subir puede haber pasado mientras esperaba
            q.validate_expiry(expires_on, today=today)
        except q.AnswerError as e:
            raise _invalid(e) from e
    new = q.Review.ACEPTADO if accept else q.Review.RECHAZADO
    if expires_on is not None and s.expires_on != expires_on:
        _set_expiry(db, actor, s, expires_on)
    s.status = new.value
    s.reviewed_by = actor.id
    s.reviewed_at = utcnow()
    s.review_comment = reason
    log = audit.record(
        db,
        entity="contractor_submission",
        entity_id=s.id,
        event="accept" if accept else "reject",
        user_id=actor.id,
        diff={"status": [q.Review.POR_REVISAR.value, new.value], "requisito": s.requirement_key},
    )
    if accept:  # compromisos como plan de acción (§11.10): crear, reprogramar, cerrar o cancelar su acción
        contractor_commitments.on_accepted(db, actor, s, c, r, today=today)
    else:
        _notify_rejected(db, s, actor_id=actor.id, log=log)
    db.commit()
    return s


def reopen(db: Session, actor: User, submission_id: int, *, reason: str | None, today: date) -> ContractorSubmission:
    """Reabrir un requisito aceptado (Aprobador, motivo obligatorio): vuelve a «falta». Solo el último envío del
    requisito, de un contratista activo y que siga aplicando. El motivo queda en la fila, nunca en audit_log. Con
    commit."""
    s, a = _submission(db, actor, submission_id)
    contractor_id = s.contractor_id
    if not p.is_approver(a):
        raise Forbidden("Solo el Aprobador reabre un requisito aceptado")
    try:
        motivo = q.clean_note(reason, what="el motivo para reabrir")
    except q.AnswerError as e:
        raise _invalid(e) from e
    db.rollback()  # foto nueva tras el cerrojo (REPEATABLE READ): el cerrojo es la primera lectura
    c = contractors_service.lock_id(db, contractor_id)
    s = db.get(ContractorSubmission, submission_id, with_for_update=True)
    contractors_service.ensure_active(c)
    r = _requirement(c, s.requirement_key)
    if s.status != q.Review.ACEPTADO:
        raise Conflict("Solo se reabre un requisito aceptado")
    latest = _latest(db, c.id, r.key)
    if latest is None or latest.id != s.id:
        raise Conflict("Este ya no es el último envío del requisito")
    if q.applicable(r, ficha_of(c)) is not q.Applies.YES:
        raise Conflict(NOT_APPLICABLE)
    uploaders = set(db.scalars(select(ContractorFile.uploaded_by).where(ContractorFile.submission_id == s.id)))
    if not p.can_reopen_requirement(a, actor_took_part=s.submitted_by == actor.id or actor.id in uploaders):
        raise Forbidden("Nadie reabre lo que envió o subió")
    s.status = q.Review.REABIERTA.value
    s.reopened_by, s.reopened_at, s.reopen_reason = actor.id, utcnow(), motivo
    audit.record(
        db,
        entity="contractor_submission",
        entity_id=s.id,
        event="reopen",
        user_id=actor.id,
        diff={"status": [q.Review.ACEPTADO.value, q.Review.REABIERTA.value], "requisito": s.requirement_key},
    )
    contractor_commitments.on_reopened(db, actor, s, today=today)
    db.commit()
    return s


# ---------- quitar lo subido por error (fase 11) ----------

NOT_WITHDRAWABLE = "Solo se quita lo que está por revisar: lo aceptado se corrige con «Reabrir»"


def _withdraw_target(db: Session, submission_id: int) -> tuple[ContractorSubmission, Contractor]:
    """Cerrojo del contratista y el envío bloqueado, con las comprobaciones comunes (activo, por revisar, aplica)."""
    contractor_id = db.get(ContractorSubmission, submission_id).contractor_id
    db.rollback()  # el cerrojo es la primera lectura: los conteos de después ven lo que otro confirmó (REPEATABLE READ)
    c = contractors_service.lock_id(db, contractor_id)
    s = db.get(ContractorSubmission, submission_id, with_for_update=True, populate_existing=True)
    contractors_service.ensure_active(c)
    if s.status != q.Review.POR_REVISAR:
        raise Conflict(NOT_WITHDRAWABLE)
    if q.applicable(_requirement(c, s.requirement_key), ficha_of(c)) is not q.Applies.YES:
        raise Conflict(NOT_APPLICABLE)
    return s, c


def _withdraw_submission(db: Session, actor: User, s: ContractorSubmission) -> None:
    s.status = q.Review.RETIRADA.value
    audit.record(
        db,
        entity="contractor_submission",
        entity_id=s.id,
        event="withdraw",
        user_id=actor.id,
        diff={"status": [q.Review.POR_REVISAR.value, q.Review.RETIRADA.value], "requisito": s.requirement_key},
    )


def withdraw_file(db: Session, actor: User, file_id: int) -> int:
    """Quita un archivo de un envío por revisar (fila y archivo físico, como retirar una evidencia). Si era el último,
    el envío queda retirado y el requisito vuelve a «Lo que falta». El archivo se borra del storage después del
    commit. «Vence el» del envío se conserva si quedan archivos (el revisor lo corrige al aceptar). Devuelve el id del
    contratista."""
    a = actor_of(actor)
    f = db.get(ContractorFile, file_id)
    if f is None or not p.can_view_contractors(a):
        raise NotFound(FILE_NOT_FOUND)
    if not p.can_edit_contractors(a):  # antes del cerrojo y de los 409: quien solo revisa no quita nada
        raise Forbidden("Solo quita un archivo quien lo subió o un Aprobador")
    s, c = _withdraw_target(db, f.submission_id)
    f = db.get(ContractorFile, file_id, with_for_update=True, populate_existing=True)
    if f is None:  # otra petición lo quitó mientras se esperaba el cerrojo
        raise NotFound(FILE_NOT_FOUND)
    if not p.can_withdraw_requirement(a, actor_is_author=f.uploaded_by == actor.id):
        raise Forbidden("Solo quita un archivo quien lo subió o un Aprobador")
    key = f.storage_key
    diff = {"submission_id": s.id, "mime": f.mime_type, "size": f.size_bytes, "sha256": f.sha256}  # nunca el nombre
    db.delete(f)
    db.flush()
    audit.record(db, entity="contractor_file", entity_id=file_id, event="withdraw", user_id=actor.id, diff=diff)
    remaining = db.scalar(select(func.count(ContractorFile.id)).where(ContractorFile.submission_id == s.id))
    if remaining == 0:
        _withdraw_submission(db, actor, s)
    db.commit()
    storage.delete(key)
    return c.id


def withdraw_submission(db: Session, actor: User, submission_id: int) -> int:
    """Retira una respuesta por revisar sin archivo («Sí» sin archivo, «No», «N/A»): el requisito vuelve a lo que
    tenía antes (sin respuesta, o el rechazado o reabierto anterior). Con archivos se quitan uno a uno. Con commit;
    devuelve el id del contratista."""
    a = actor_of(actor)
    s = db.get(ContractorSubmission, submission_id)
    if s is None or not p.can_view_contractors(a):
        raise NotFound(SUBMISSION_NOT_FOUND)
    if not p.can_edit_contractors(a):
        raise Forbidden("Solo retira una respuesta quien la envió o un Aprobador")
    s, c = _withdraw_target(db, submission_id)
    if not p.can_withdraw_requirement(a, actor_is_author=s.submitted_by == actor.id):
        raise Forbidden("Solo retira una respuesta quien la envió o un Aprobador")
    has_files = db.scalar(select(func.count(ContractorFile.id)).where(ContractorFile.submission_id == s.id))
    if has_files:
        raise Conflict("Esta respuesta tiene archivos: quítalos uno a uno")
    _withdraw_submission(db, actor, s)
    db.commit()
    return c.id


def active_managers(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(
                User.active.is_(True),
                User.contractor_manager.is_(True),
                User.global_role != p.GlobalRole.ADMIN,  # el admin nunca recibe avisos (§2.1)
            )
            .order_by(User.id)
        )
    )


def _notify_rejected(db: Session, s: ContractorSubmission, *, actor_id: int, log) -> None:
    """A cada gestor activo, menos quien rechazó: solo el id del contratista y del envío (§11.8)."""
    kind = NoticeKind.CONTRATISTA_RECHAZADO
    for user in active_managers(db):
        notifications.add(
            db,
            recipient=user,
            kind=kind,
            dedupe_key=event_dedupe_key(user.id, kind, s.id, audit_id=notifications.audit_id(db, log)),
            actor_id=actor_id,
            data={"contratista_id": s.contractor_id, "envio_id": s.id},
        )


def rejection_still_open(db: Session, data: dict) -> bool:
    """El envío rechazado sigue siendo el último de su requisito (nadie subió algo nuevo) y el contratista activo."""
    s = db.get(ContractorSubmission, (data or {}).get("envio_id"))
    if s is None or s.status != q.Review.RECHAZADO or not s.contractor.active:
        return False
    latest = latest_by_contractor(db, [s.contractor_id]).get(s.contractor_id, {}).get(s.requirement_key)
    return latest is not None and latest.id == s.id


# ---------- bandeja «Por revisar» ----------


@dataclass(frozen=True)
class InboxItem:
    submission: ContractorSubmission
    contractor: Contractor
    requirement: q.Requirement


def inbox(db: Session, actor: User) -> list[InboxItem]:
    """Lo por revisar de los temas del actor, de contratistas activos, sin lo que él envió o subió; lo más antiguo
    primero."""
    a = actor_of(actor)
    if not p.can_review_any_topic(a):
        raise Forbidden("No revisas ningún tema")
    return _pending_for(db, a, actor.id)


def _pending_for(db: Session, a: p.Actor, user_id: int) -> list[InboxItem]:
    rows = db.scalars(
        select(ContractorSubmission)
        .join(Contractor, Contractor.id == ContractorSubmission.contractor_id)
        .where(ContractorSubmission.status == q.Review.POR_REVISAR, Contractor.active.is_(True))
        .order_by(ContractorSubmission.submitted_at, ContractorSubmission.id)
    )
    out = []
    for s in rows:
        r = template_of(s.contractor).by_key.get(s.requirement_key)
        if r is None or q.applicable(r, ficha_of(s.contractor)) is not q.Applies.YES:
            continue  # ya no aplica (cambió la ficha): no cuenta ni se revisa
        if p.can_review_submission(a, r.topic, actor_took_part=_took_part(s, user_id)):
            out.append(InboxItem(submission=s, contractor=s.contractor, requirement=r))
    return out


def pending_items_for(db: Session, user: User) -> list[InboxItem]:
    """Lo que le toca revisar a la persona, con la regla del aviso diario (§11.8; también el «Por revisar» del inicio,
    fase 11): sus temas asignados y, si es coordinador de planta activo, también lo que ningún revisor asignado puede
    revisar (tema sin revisor, o todos los asignados enviaron o subieron ese documento). Nunca lo que ella envió o
    subió; nunca al admin por ser aprobador. Un Aprobador no ve como suyo lo de un tema que tiene revisor."""
    a = actor_of(user)
    if not p.can_review_contractors_on_home(a):
        return []
    if not p.is_plant_coordinator(a):
        return _pending_for(db, a, user.id)  # revisor con la marca: solo sus temas
    eligible = contractor_reviewers.eligible_reviewers(db)

    def mine(item: InboxItem) -> bool:
        topic = item.requirement.topic
        if topic in a.reviewer_topics:
            return True
        return all(_took_part(item.submission, uid) for uid in eligible[topic])  # nadie asignado puede revisarlo

    return [item for item in _pending_for(db, a, user.id) if mine(item)]


def pending_count_for(db: Session, user: User) -> int:
    """Para el aviso diario (§11.8): cuántos documentos tiene por revisar (`pending_items_for`)."""
    return len(pending_items_for(db, user))


# ---------- archivos ----------


@dataclass(frozen=True)
class Download:
    path: Path
    mime_type: str
    file_name: str


def open_file(db: Session, actor: User, file_id: int, *, view: bool) -> Download:
    """Ver (vista previa de la bandeja) o descargar: fuera del módulo 404; sin permiso del tema 403. Cada una queda en
    audit_log (con commit), sin el nombre del archivo."""
    a = actor_of(actor)
    f = db.get(ContractorFile, file_id)
    if f is None or not p.can_view_contractors(a):
        raise NotFound(FILE_NOT_FOUND)
    s = db.get(ContractorSubmission, f.submission_id)
    r = _requirement(s.contractor, s.requirement_key)
    if not p.can_download_requirement_file(a, r.topic):
        raise Forbidden("Solo los gestores, los aprobadores y los revisores del tema ven este documento")
    if not storage.exists(f.storage_key):
        raise NotFound(FILE_MISSING)
    audit.record(
        db,
        entity="contractor_file",
        entity_id=f.id,
        event="view" if view else "download",
        user_id=actor.id,
        diff={"submission_id": s.id},
    )
    db.commit()
    return Download(path=storage.path_for(f.storage_key), mime_type=f.mime_type, file_name=f.file_name)


# ---------- resumen ----------


@dataclass(frozen=True)
class CategorySummary:
    category: Category
    completos: int
    con_compromisos: int
    pendientes: int


@dataclass(frozen=True)
class Summary:
    categories: list[CategorySummary]
    by_topic: dict[Topic, int]  # documentos por revisar por tema (contratistas activos)


def summary(db: Session, actor: User, today: date) -> Summary:
    """Por categoría (un contratista en dos categorías cuenta en ambas) y por revisar por tema."""
    contractors_service.ensure_can_view(actor)
    active = list(db.scalars(select(Contractor).where(Contractor.active.is_(True))))
    evals = evaluations(db, active, today)
    counts: dict[str, dict[q.Status, int]] = {cat.value: dict.fromkeys(q.Status, 0) for cat in Category}
    cats = db.execute(
        select(ContractorCategory.contractor_id, ContractorCategory.category).where(
            ContractorCategory.contractor_id.in_([c.id for c in active])
        )
    ).all()
    for cid, cat in cats:
        counts[cat][evals[cid].status] += 1
    by_topic = dict.fromkeys(Topic, 0)
    everyone = p.Actor(p.GlobalRole.COORDINADOR_PLANTA)  # todo lo por revisar, sin excluir a nadie
    for item in _pending_for(db, everyone, 0):
        by_topic[item.requirement.topic] += 1
    return Summary(
        categories=[
            CategorySummary(
                Category(cat),
                completos=v[q.Status.COMPLETO],
                con_compromisos=v[q.Status.CON_COMPROMISOS],
                pendientes=v[q.Status.PENDIENTE],
            )
            for cat, v in counts.items()
        ],
        by_topic=by_topic,
    )

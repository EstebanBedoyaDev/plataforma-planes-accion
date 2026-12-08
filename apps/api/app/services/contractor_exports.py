"""Exportación para auditoría (decisión del cliente, 2026-12-08; reglas-negocio §11.11).

- **Excel de todos los contratistas** (`can_export_contractors`: Aprobador, gestores y revisores de Legal): categorías,
  activo, estado, avance, contrato vigente, compromisos abiertos y una columna por requisito. Sin datos personales.
- **Expediente ZIP de un contratista**: los documentos **aceptados** de los temas que quien descarga ya puede ver, el
  contrato vigente si puede ver contratos y `resumen.xlsx`. Nombres saneados por requisito (`S1-03_Patente-de-
  comercio/01.pdf`); nunca el nombre original. 403 si no puede ver ningún documento.

Cada descarga queda en `audit_log` (con commit), con conteos: sin nombres de archivo ni de contratistas.
"""

from __future__ import annotations

import io
import os
import tempfile
import time
import zipfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import storage
from app.config import plant_date
from app.domain import contractor_export as ex
from app.domain import contractor_questionnaire as q
from app.domain import permissions as p
from app.domain.condition import Status
from app.domain.contractors import CATEGORY_LABEL, TOPIC_LABEL, Category
from app.file_types import EXTENSIONS, KIND_BY_MIME
from app.models import Action, Contractor, ContractorCommitment, ContractorFile, ContractorSubmission, User
from app.services import audit, contractor_answers
from app.services import contractors as contractors_service
from app.services.actors import actor_of
from app.services.errors import Forbidden

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ZIP = "application/zip"
CLOSED = (Status.COMPLETADA, Status.CANCELADA)


def _ensure_can_export(actor: User) -> None:
    if not p.can_export_contractors(actor_of(actor)):
        raise Forbidden("Solo el Aprobador, los gestores y los revisores de Legal exportan contratistas")


def _open_commitments(db: Session) -> Counter[int]:
    rows = db.execute(
        select(ContractorCommitment.contractor_id, func.count())
        .join(Action, Action.id == ContractorCommitment.action_id)
        .where(Action.status.not_in(CLOSED))
        .group_by(ContractorCommitment.contractor_id)
    ).all()
    return Counter(dict(rows))


def _workbook_bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sheet(wb: Workbook, title: str, headers: list[str], rows: list[list[object]]) -> None:
    ws = wb.active if wb.active.title == "Sheet" else wb.create_sheet()
    ws.title = title
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([ex.safe(v) for v in row])
    ws.freeze_panes = "B2"


def export_list(db: Session, actor: User, *, today: date) -> bytes:
    """Todos los contratistas (activos e inactivos). Con commit (la entrada de audit_log)."""
    _ensure_can_export(actor)
    contractors_service.ensure_can_view(actor)
    contractors = list(
        db.scalars(
            select(Contractor)
            .options(selectinload(Contractor.categories), selectinload(Contractor.contracts))
            .order_by(Contractor.name, Contractor.id)
        )
    )
    latest = contractor_answers.latest_by_contractor(db, [c.id for c in contractors])
    commitments = _open_commitments(db)
    template = q.TEMPLATE  # una columna por requisito de la plantilla vigente (hoy la única versión)
    codes = ex.codes(template)
    headers = [
        "Empresa",
        "Categorías",
        "Activo",
        "Estado",
        "Avance",
        "Contrato vigente",
        "Fin del contrato",
        "Contrato",
        "Compromisos abiertos",
        *[ex.header(r, codes[r.key]) for r in template.requirements],
    ]
    rows = []
    for c in contractors:
        subs = latest.get(c.id, {})
        ev = contractor_answers.evaluate(c, subs, today)
        ficha = contractor_answers.ficha_of(c)
        contract = c.contracts[0] if c.contracts else None
        row: list[object] = [
            c.name,
            ", ".join(CATEGORY_LABEL[Category(x.category)] for x in c.categories),
            "Sí" if c.active else "No",
            ex.STATUS_LABEL[ev.status.value],
            f"{ev.checked} de {ev.total}",
            contract.number if contract else "",
            ex.fmt(contract.end_date) if contract else "",
            ("Vencido" if contract.end_date < today else "Vigente") if contract else "Sin contrato",
            commitments.get(c.id, 0),
        ]
        for r in template.requirements:
            s = subs.get(r.key)
            review = q.Review(s.status) if s else None
            expiry = q.expiry_of(s.expires_on, today) if s and review is q.Review.ACEPTADO else None
            row.append(
                ex.requirement_cell(
                    q.applicable(r, ficha),
                    review,
                    q.Answer(s.answer) if s else None,
                    s.commitment_date if s else None,
                    expiry,
                )
            )
        rows.append(row)
    wb = Workbook()
    _sheet(wb, "Contratistas", headers, rows)
    data = _workbook_bytes(wb)
    audit.record(
        db,
        entity="contractor",
        entity_id=0,  # todos: la exportación no es de un contratista
        event="export",
        user_id=actor.id,
        diff={"contratistas": len(contractors), "formato": "xlsx"},
    )
    db.commit()
    return data


@dataclass(frozen=True)
class Dossier:
    path: Path  # temporal: lo borra quien lo sirve
    file_name: str


def _ext(mime: str) -> str:
    kind = KIND_BY_MIME.get(mime)
    return EXTENSIONS[kind][0] if kind else ".bin"


TEMP_PREFIX = "expediente-"
STALE_AFTER_S = 3600


def _sweep_stale(now_ts: float) -> None:
    """Respaldo: borra expedientes temporales de más de una hora (una descarga cortada que no llegó a borrarlo)."""
    for old in Path(tempfile.gettempdir()).glob(f"{TEMP_PREFIX}*.zip"):
        try:
            if now_ts - old.stat().st_mtime > STALE_AFTER_S:
                old.unlink(missing_ok=True)
        except OSError:
            pass


def stream_and_delete(path: Path, chunk: int = 64 * 1024) -> Iterator[bytes]:
    """Envía el ZIP y lo borra al terminar, también si el cliente corta la descarga (el generador se cierra)."""
    try:
        with path.open("rb") as fh:
            while data := fh.read(chunk):
                yield data
    finally:
        path.unlink(missing_ok=True)


def dossier(db: Session, actor: User, contractor_id: int, *, today: date) -> Dossier:
    """ZIP del expediente. Con commit (la entrada de audit_log)."""
    a = actor_of(actor)
    c = contractors_service.get(db, actor, contractor_id)  # 404 fuera del módulo
    template = contractor_answers.template_of(c)
    if not p.can_download_dossier(a):
        raise Forbidden("No puedes ver ningún documento de este contratista")
    downloadable = {t for t in {r.topic for r in template.requirements} if p.can_download_requirement_file(a, t)}
    with_contract = p.can_view_contracts(a)
    codes = ex.codes(template)
    ficha = contractor_answers.ficha_of(c)
    subs = contractor_answers.latest_by_contractor(db, [c.id]).get(c.id, {})
    reviewers = {
        u.id: u.full_name
        for u in db.scalars(select(User).where(User.id.in_({s.reviewed_by for s in subs.values()} - {None})))
    }
    files_by_sub: dict[int, list[ContractorFile]] = {}
    for f in db.scalars(
        select(ContractorFile)
        .join(ContractorSubmission, ContractorSubmission.id == ContractorFile.submission_id)
        .where(ContractorSubmission.id.in_([s.id for s in subs.values()]))
        .order_by(ContractorFile.id)
    ):
        files_by_sub.setdefault(f.submission_id, []).append(f)

    _sweep_stale(time.time())
    fd, tmp = tempfile.mkstemp(prefix=TEMP_PREFIX, suffix=".zip")
    os.close(fd)
    path = Path(tmp)
    n_files = 0
    contract_in = False
    summary: list[list[object]] = []
    try:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for r in template.requirements:
                applies = q.applicable(r, ficha)
                s = subs.get(r.key)
                review = q.Review(s.status) if s else None
                in_zip = 0
                if s and review is q.Review.ACEPTADO and applies is q.Applies.YES and r.topic in downloadable:
                    folder = f"{codes[r.key]}_{ex.slug(r.short_name)}"
                    for i, f in enumerate(files_by_sub.get(s.id, []), start=1):
                        if storage.exists(f.storage_key):
                            z.write(storage.path_for(f.storage_key), f"{folder}/{i:02d}{_ext(f.mime_type)}")
                            in_zip += 1
                n_files += in_zip
                expiry = q.expiry_of(s.expires_on, today) if s and review is q.Review.ACEPTADO else None
                summary.append(
                    [
                        codes[r.key],
                        r.short_name,
                        TOPIC_LABEL[r.topic],
                        ex.requirement_cell(
                            applies, review, q.Answer(s.answer) if s else None, s.commitment_date if s else None, expiry
                        ),
                        ex.ANSWER_LABEL.get(q.Answer(s.answer), "") if s else "",
                        reviewers.get(s.reviewed_by, "") if s else "",
                        ex.fmt(plant_date(s.reviewed_at)) if s and s.reviewed_at else "",
                        ex.fmt(s.commitment_date) if s else "",
                        ex.fmt(s.expires_on) if s else "",
                        in_zip,
                    ]
                )
            contract = c.contracts[0] if c.contracts else None
            if with_contract and contract is not None and storage.exists(contract.storage_key):
                z.write(storage.path_for(contract.storage_key), f"contrato/01{_ext(contract.mime_type)}")
                n_files += 1
                contract_in = True
            wb = Workbook()
            _sheet(
                wb,
                "Resumen",
                [
                    "Código",
                    "Requisito",
                    "Tema",
                    "Estado",
                    "Respuesta",
                    "Revisor",
                    "Fecha de revisión",
                    "Compromiso",
                    "Vence el",
                    "Archivos en el expediente",
                ],
                summary,
            )
            z.writestr("resumen.xlsx", _workbook_bytes(wb))
        audit.record(
            db,
            entity="contractor",
            entity_id=c.id,
            event="export_dossier",
            user_id=actor.id,
            diff={"archivos": n_files, "contrato": contract_in},
        )
        db.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return Dossier(path=path, file_name=f"expediente-contratista-{c.id}.zip")

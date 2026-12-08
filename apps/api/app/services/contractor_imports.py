"""Importador de contratistas (reglas-negocio §11, regla 5): vista previa → confirmación humana → commit transaccional.

- Importan quienes editan contratistas (`can_edit_contractors`: aprobadores y gestores). Se comprueba antes de leer
  el archivo.
- Vista previa: crea un `ContractorImportBatch` en `preview` cuyo `report` guarda solo conteos, advertencias y nº y
  motivo de las filas omitidas (nunca datos de las filas). Una empresa ya registrada se omite y se avisa (decisión
  del 2026-12-07): los existentes se editan en su ficha.
- Confirmación: el archivo se reenvía, su sha256 debe coincidir con el del lote (409) y se vuelve a analizar; nunca
  se confía en filas del navegador. Si hay filas omitidas hay que aceptarlo. Solo quien creó el lote lo confirma o
  descarta (otro: 404). Una transacción: todos los contratistas (alcance «servicio general» por defecto, ajuste del
  2026-12-07) con su audit_log y el lote confirmado.
- El archivo no se guarda (trae datos personales de contacto).
"""

import hashlib
from dataclasses import dataclass
from io import BytesIO

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import utcnow
from app.domain.contractors import DEFAULT_IMPORT_SCOPE
from app.file_types import IMPORT_KINDS, UnsupportedFile, detect
from app.importers.excel_contractors import ContractorPreview, SkippedRow, parse_workbook
from app.importers.excel_plan import ImportError_
from app.models import Contractor, ContractorImportBatch, User
from app.services import audit
from app.services import contractors as contractors_service
from app.services.errors import Conflict, Invalid, NotFound

NOT_FOUND = "Importación no encontrada"
ALREADY = "Ya está registrada en la plataforma"
SCOPE_WARNING = (
    "El alcance de la actividad queda en «Servicio general» para todos: cámbialo en la ficha si alguno es de cultivo, "
    "extractora o cadena de suministro."
)


def ensure_can_import(actor: User) -> None:
    contractors_service.ensure_can_edit(actor)


def _parse(db: Session, data: bytes, file_name: str) -> ContractorPreview:
    try:
        detect(BytesIO(data), IMPORT_KINDS, allow_active_content=True)
    except UnsupportedFile as e:
        raise Invalid(str(e)) from e
    try:
        prev = parse_workbook(data, file_name)
    except ImportError_ as e:
        raise Invalid(str(e)) from e
    existing = set(db.scalars(select(Contractor.name_key)))
    keep = []
    for d in prev.drafts:
        if d.name_key in existing:
            prev.skipped.append(SkippedRow(d.row, ALREADY))
        else:
            keep.append(d)
    prev.drafts = keep
    prev.skipped.sort(key=lambda s: s.row)
    if prev.drafts:
        prev.warnings.append(SCOPE_WARNING)
    return prev


def _report(prev: ContractorPreview) -> dict:
    return {
        "contratistas": len(prev.drafts),
        "advertencias": prev.warnings,
        "omitidas": [{"fila": s.row, "motivo": s.reason} for s in prev.skipped],
    }


@dataclass
class PreviewResult:
    batch: ContractorImportBatch
    preview: ContractorPreview


def preview(db: Session, actor: User, *, data: bytes, file_name: str) -> PreviewResult:
    ensure_can_import(actor)
    prev = _parse(db, data, file_name)
    batch = ContractorImportBatch(
        file_name=file_name[:255],
        sha256=prev.sha256,
        status="preview",
        report=_report(prev),
        created_by=actor.id,
        created_at=utcnow(),
    )
    db.add(batch)
    db.flush()
    audit.record(
        db,
        entity="contractor_import",
        entity_id=batch.id,
        event="preview",
        user_id=actor.id,
        diff={"sha256": [None, prev.sha256], "contratistas": [None, len(prev.drafts)]},
    )
    db.commit()
    return PreviewResult(batch, prev)


def _lock_own_batch(db: Session, actor: User, batch_id: int) -> ContractorImportBatch:
    batch = db.scalar(
        select(ContractorImportBatch)
        .where(ContractorImportBatch.id == batch_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if batch is None or batch.created_by != actor.id:
        raise NotFound(NOT_FOUND)
    if batch.status == "confirmado":
        raise Conflict("Esta importación ya se confirmó")
    if batch.status == "descartado":
        raise Conflict("Esta vista previa se descartó: vuelve a cargar el archivo")
    return batch


def confirm(
    db: Session, actor: User, batch_id: int, *, data: bytes, accept_skipped: bool
) -> tuple[list[Contractor], int]:
    """Crea los contratistas de la vista previa. Devuelve (creados, filas omitidas) para el aviso de la web."""
    ensure_can_import(actor)
    batch = _lock_own_batch(db, actor, batch_id)
    if hashlib.sha256(data).hexdigest() != batch.sha256:
        raise Conflict("El archivo no es el mismo de la vista previa: vuelve a cargarlo para revisarlo de nuevo")
    prev = _parse(db, data, batch.file_name)
    if prev.skipped and not accept_skipped:
        raise Invalid("Hay filas que no se importan: confírmalo para continuar")
    if not prev.drafts:
        raise Invalid("No hay contratistas nuevos para importar")
    created = []
    try:  # la clave única puede saltar en un flush (otra persona registró la empresa a la vez), no solo al final
        for d in prev.drafts:
            fields = {**d.fields, "name": d.name, "activity_scope": DEFAULT_IMPORT_SCOPE.value}
            cats = [c.value for c in d.categories]
            c = contractors_service.build(fields, cats, created_by=actor.id)
            db.add(c)
            db.flush()
            diff = contractors_service.creation_diff(c, cats)
            diff["lote"] = [None, batch.id]
            audit.record(db, entity="contractor", entity_id=c.id, event="import", user_id=actor.id, diff=diff)
            created.append(c)
        batch.status = "confirmado"
        batch.resolved_at = utcnow()
        batch.report = _report(prev)
        audit.record(
            db,
            entity="contractor_import",
            entity_id=batch.id,
            event="confirm",
            user_id=actor.id,
            diff={
                "status": ["preview", "confirmado"],
                "contratistas": len(created),
                "omitidas_aceptadas": len(prev.skipped),
            },
        )
        db.commit()
    except IntegrityError as e:  # otra persona registró una de las empresas a la vez
        db.rollback()
        raise Conflict("Otra persona registró contratistas a la vez: vuelve a cargar el archivo") from e
    return created, len(prev.skipped)


def discard(db: Session, actor: User, batch_id: int) -> None:
    ensure_can_import(actor)
    batch = _lock_own_batch(db, actor, batch_id)
    batch.status = "descartado"
    batch.resolved_at = utcnow()
    audit.record(
        db,
        entity="contractor_import",
        entity_id=batch.id,
        event="discard",
        user_id=actor.id,
        diff={"status": ["preview", "descartado"]},
    )
    db.commit()

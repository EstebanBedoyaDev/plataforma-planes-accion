"""Importador de Excel (docs/reglas-negocio.md §9): vista previa → confirmación humana → commit transaccional.

- Solo los aprobadores importan (`can_manage_plans`: coordinador de planta o admin). "Hoy" lo pasa el router
  (`plant_today_dep`): la API no acepta otra fecha de corte; `as_of` queda para el CLI (`make import-check`).
- Vista previa: departamento de destino elegido (existente y activo); el deducido del archivo es solo una sugerencia.
  Crea un `ImportBatch` en `preview` cuyo `report` guarda resumen, advertencias y nº de las filas omitidas: nunca
  filas ni nombres. Alias del departamento elegido; uno cuyo usuario ya no puede ser responsable, o que es el propio
  actor (nadie se asigna una acción), cuenta como sin resolver.
- Confirmación: nunca confía en filas del navegador. Se reenvía el archivo, se comprueba su sha256 con el del lote y
  se vuelve a analizar. Solo quien creó el lote lo confirma o descarta (otro: 404). Una sola transacción: plan,
  acciones con el estado del Excel, alias nuevos y lote confirmado, todo con audit_log.
- Duplicado: mismo sha256 que un lote confirmado (cualquier departamento) → exige aceptación explícita.
- Importar otra vez crea otro plan: nunca modifica uno existente.
- Fase 8: la confirmación exige la fecha de finalización del plan y, si hay filas sin fecha límite (formato de
  Infraestructura), los días por prioridad: `apply_priority_dates` fija hoy + días con tope en esa fecha (todo con
  "hoy" de la planta del momento de confirmar). Nº de las acciones con `assign_sequence`.
- Archivo original (fase 5): la vista previa valida su tipo con el detector común (.xlsx/.xlsm, `IMPORT_KINDS`) sin
  guardarlo; la confirmación lo guarda en el almacenamiento al empezar, antes de tomar ningún cerrojo (E/S de
  disco), y lo borra si la transacción no llega al commit (archivo -> BD). Lo descargan solo los aprobadores
  (`can_download_original_file`), con audit_log de cada descarga; nunca el nombre en el diff.

Orden de bloqueos: lote -> candidatos a responsable (usuario -> membresías, como users.py y actions.py) ->
departamento. `users.set_memberships` bloquea el usuario y luego el departamento (FK de la membresía): bloquear el
departamento antes que los candidatos podría cruzarse con él (deadlock 1213).
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from io import BytesIO

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import storage
from app.config import utcnow
from app.domain import permissions as p
from app.domain.condition import Status
from app.domain.plans import PlanStatus
from app.file_types import IMPORT_KINDS, KIND_BY_MIME, MIME, UnsupportedFile, detect, safe_display_name
from app.importers.excel_plan import (
    ImportError_,
    ImportPreview,
    apply_priority_dates,
    assign_sequence,
    check_priority_days,
    normalize_name,
    parse_workbook,
)
from app.models import Action, Department, ImportBatch, Plan, ResponsibleAlias, User
from app.services import audit, notifications
from app.services.actions import check_responsible
from app.services.actors import actor_of
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.evidences import Download
from app.services.plans import active_department, as_json, insert, responsible_candidates

NOT_FOUND = "Importación no encontrada"
NO_ORIGINAL = "Este plan no tiene archivo original"
MAX_UPLOAD = 10 * 1024 * 1024
RETRY = "Otra operación cambió los datos a la vez: vuelve a intentarlo"
INITIAL_STATUSES = (PlanStatus.BORRADOR, PlanStatus.ACTIVO)


@dataclass
class Duplicate:
    plan_id: int
    title: str


@dataclass
class PreviewResult:
    batch: ImportBatch
    preview: ImportPreview
    department: Department
    candidates: list[User]
    duplicate: Duplicate | None


@dataclass
class Decisions:
    title: str
    status: str = PlanStatus.BORRADOR
    responsibles: Mapping[str, int | None] = field(default_factory=dict)  # nombre sin resolver -> usuario o None
    accept_duplicate: bool = False
    accept_skipped: bool = False
    end_date: date | None = None  # fecha de finalización del plan: obligatoria (fase 8)
    days_by_priority: Mapping[str, int] | None = None  # obligatoria si hay filas sin fecha (Infraestructura)


def can_import(actor: User) -> bool:
    return p.can_manage_plans(actor_of(actor))


def ensure_can_import(actor: User) -> None:
    """Se comprueba antes de leer el archivo: de quien no puede importar no se analiza nada."""
    if not can_import(actor):
        raise Forbidden


def _department(db: Session, department_id: int) -> Department:
    dept = db.get(Department, department_id)
    if dept is None or not dept.active:
        raise Invalid("El departamento no existe o está inactivo")
    return dept


def _valid_aliases(db: Session, department_id: int, candidates: list[User]) -> dict[str, int]:
    """Alias del departamento cuyo usuario hoy puede ser responsable y no es el actor (ya excluido de candidatos)."""
    ok = {u.id for u in candidates}
    rows = db.scalars(select(ResponsibleAlias).where(ResponsibleAlias.department_id == department_id))
    return {a.alias_normalized: a.user_id for a in rows if a.user_id in ok}


def _parse(data: bytes, file_name: str, *, today: date, dept: Department, aliases: dict[str, int]) -> ImportPreview:
    try:
        # El mismo detector que al guardar: nada pasa la vista previa y falla luego al confirmar.
        detect(BytesIO(data), IMPORT_KINDS, allow_active_content=True)
    except UnsupportedFile as e:
        raise Invalid(str(e)) from e
    try:
        return parse_workbook(data, file_name, as_of=today, responsible_aliases=aliases, warn_days=dept.warn_days)
    except ImportError_ as e:
        raise Invalid(str(e)) from e


def _duplicate(db: Session, sha256: str) -> Duplicate | None:
    """El plan del lote confirmado más reciente con el mismo archivo (las vistas previas no cuentan)."""
    row = db.execute(
        select(Plan.id, Plan.title)
        .join(ImportBatch, ImportBatch.plan_id == Plan.id)
        .where(ImportBatch.sha256 == sha256, ImportBatch.status == "confirmado")
        .order_by(ImportBatch.id.desc())
        .limit(1)
    ).first()
    return Duplicate(plan_id=row.id, title=row.title) if row else None


def _report(prev: ImportPreview, extra_warnings: list[str] | None = None) -> dict:
    """Lo que se guarda del análisis: totales, advertencias (sin valores de celdas) y nº de fila de las omitidas.
    Nunca filas ni nombres, ni la condición (se calcula, no se guarda): solo la fecha del análisis."""
    return {
        "perfil": prev.profile.value,
        "plantilla": prev.template,
        "analizado_al": prev.as_of.isoformat(),
        "acciones": len(prev.actions),
        "advertencias": [*prev.warnings, *(extra_warnings or [])],
        "omitidas": [{"fila": s.row, "motivo": s.reason} for s in prev.skipped],
    }


# ---------- vista previa ----------


def preview(db: Session, actor: User, *, data: bytes, file_name: str, department_id: int, today: date) -> PreviewResult:
    ensure_can_import(actor)
    dept = _department(db, department_id)
    candidates = responsible_candidates(db, dept.id, exclude_user_id=actor.id)
    prev = _parse(data, file_name, today=today, dept=dept, aliases=_valid_aliases(db, dept.id, candidates))
    batch = ImportBatch(
        file_name=file_name[:255],
        sha256=prev.sha256,
        department_id=dept.id,
        profile=prev.profile.value,
        status="preview",
        report=_report(prev),
        created_by=actor.id,
        created_at=utcnow(),
    )
    db.add(batch)
    db.flush()
    audit.record(
        db,
        entity="import_batch",
        entity_id=batch.id,
        event="preview",
        user_id=actor.id,
        diff={"department_id": [None, dept.id], "sha256": [None, prev.sha256], "perfil": [None, prev.profile.value]},
    )
    db.commit()
    return PreviewResult(batch, prev, dept, candidates, _duplicate(db, prev.sha256))


# ---------- confirmación y descarte ----------


def _lock_own_batch(db: Session, actor: User, batch_id: int) -> ImportBatch:
    batch = db.scalar(
        select(ImportBatch)
        .where(ImportBatch.id == batch_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if batch is None or batch.created_by != actor.id:
        raise NotFound(NOT_FOUND)
    if batch.status == "confirmado":
        raise Conflict("Esta importación ya se confirmó: abre el plan creado")
    if batch.status == "descartado":
        raise Conflict("Esta vista previa se descartó: vuelve a cargar el archivo")
    return batch


@dataclass
class PlanDates:
    days: dict[str, int] | None
    calculated: int
    capped: int
    own_after_end: int
    warnings: list[str]


def _plan_dates(prev: ImportPreview, decisions: Decisions, *, today: date, warn_days: int) -> PlanDates:
    """Fecha de finalización (obligatoria) y fechas de las filas sin fecha límite (días por prioridad, con tope)."""
    end = decisions.end_date
    if end is None:
        raise Invalid("Indica la fecha de finalización del plan")
    days = None
    calculated = capped = 0
    if any(a.needs_due for a in prev.actions):
        if decisions.days_by_priority is None:
            raise Invalid("Indica los días por prioridad para las acciones sin fecha límite")
        try:
            days = check_priority_days(dict(decisions.days_by_priority))
        except ValueError as e:
            raise Invalid(str(e)) from e
        r = apply_priority_dates(prev.actions, today=today, plan_end=end, days_by_priority=days, warn_days=warn_days)
        calculated, capped = r.calculated, r.capped
    own_after_end = sum(1 for a in prev.actions if not a.needs_due and a.due_date > end)
    warnings = []
    if calculated:
        warnings.append(
            f"{calculated} acción(es) sin fecha recibieron una según su prioridad; {capped} quedaron en la "
            "fecha de finalización del plan."
        )
    if own_after_end:
        warnings.append(f"{own_after_end} acción(es) tienen fecha límite posterior a la finalización del plan.")
    return PlanDates(days, calculated, capped, own_after_end, warnings)


def confirm(db: Session, actor: User, batch_id: int, *, data: bytes, decisions: Decisions, today: date) -> Plan:
    """Archivo original antes que la BD y sin cerrojos (E/S de disco): se guarda primero y se borra si la
    confirmación no llega al commit (cualquier validación que falle, incluida la del sha256)."""
    ensure_can_import(actor)
    with storage.stage(
        BytesIO(data), max_bytes=MAX_UPLOAD, allowed=IMPORT_KINDS, allow_active_content=True
    ) as original:
        plan = _confirm(db, actor, batch_id, data=data, decisions=decisions, today=today, original=original)
        original.keep()
    return plan


def _confirm(
    db: Session,
    actor: User,
    batch_id: int,
    *,
    data: bytes,
    decisions: Decisions,
    today: date,
    original: storage.Staged,
) -> Plan:
    batch = _lock_own_batch(db, actor, batch_id)
    if hashlib.sha256(data).hexdigest() != batch.sha256:
        raise Conflict("El archivo no es el mismo de la vista previa: vuelve a cargarlo para revisarlo de nuevo")
    title = (decisions.title or "").strip()
    if not title:
        raise Invalid("El título es obligatorio")
    if decisions.status not in INITIAL_STATUSES:
        raise Invalid("El plan importado empieza en borrador o activo")

    dept = _department(db, batch.department_id)  # sin bloqueo todavía: ver el orden en el docstring del módulo
    candidates = responsible_candidates(db, dept.id, exclude_user_id=actor.id)
    prev = _parse(data, batch.file_name, today=today, dept=dept, aliases=_valid_aliases(db, dept.id, candidates))
    if not prev.actions:
        raise Invalid("Ninguna fila del archivo se puede importar")

    chosen = {normalize_name(name): uid for name, uid in decisions.responsibles.items()}
    if missing := [n for n in prev.unresolved_responsibles if normalize_name(n) not in chosen]:
        raise Invalid(f"Falta decidir el responsable de: {', '.join(missing)}")
    new_aliases = {normalize_name(n): chosen[normalize_name(n)] for n in prev.unresolved_responsibles}
    for uid in sorted(({a.responsible_user_id for a in prev.actions} | set(new_aliases.values())) - {None}):
        check_responsible(db, actor, uid, dept.id)  # bloquea usuario -> membresías (como users.py)
    dept = active_department(db, dept.id)  # bloqueo: inactivo ahora → 422; serializa los alias del departamento

    duplicate = _duplicate(db, batch.sha256)
    if duplicate and not decisions.accept_duplicate:
        raise Conflict(
            f"Este archivo ya se importó en el plan «{duplicate.title}». Para importarlo otra vez, confírmalo "
            "explícitamente."
        )
    if prev.skipped and not decisions.accept_skipped:
        raise Conflict(f"{len(prev.skipped)} fila(s) no se pueden importar. Para continuar sin ellas, acéptalo.")

    dates = _plan_dates(prev, decisions, today=today, warn_days=dept.warn_days)
    dated_starts = [a.start_date for a in prev.actions if a.start_date]
    start_date = prev.plan_start or min(dated_starts, default=None) or min(a.due_date for a in prev.actions)
    plan = insert(
        db,
        actor,
        department_id=dept.id,
        title=title,
        start_date=start_date,
        end_date=decisions.end_date,
        status=decisions.status,
        event="import",
        extra_diff={"import_batch_id": batch.id},
    )

    seqs, _ = assign_sequence([a.seq for a in prev.actions])  # su advertencia ya va en prev.warnings
    for seq, draft in zip(seqs, prev.actions, strict=True):
        responsible_id = draft.responsible_user_id or new_aliases.get(normalize_name(draft.responsible_raw or ""))
        values = {
            "finding": draft.finding,
            "action_text": draft.action_text,
            "expected_evidence": draft.expected_evidence,
            "responsible_id": responsible_id,
            "priority": draft.priority,
            "district": draft.district,
            "farm": draft.farm,
            "category": draft.category,
            "area": draft.area,
            "start_date": draft.start_date,
            "due_date": draft.due_date,
            "original_due_date": draft.due_date,
            "status": draft.status,
        }
        action = Action(plan_id=plan.id, seq=seq, **values)
        db.add(action)
        db.flush()
        audit.record(
            db,
            entity="action",
            entity_id=action.id,
            event="import",
            user_id=actor.id,
            diff={
                "plan_id": [None, plan.id],
                "seq": [None, seq],
                **{f: [None, as_json(v.value if isinstance(v, Status) else v)] for f, v in values.items()},
                "import_batch_id": batch.id,
                "fila_excel": draft.row,
            },
        )

    try:
        _save_aliases(db, actor, dept.id, new_aliases)
    except IntegrityError as e:  # respaldo del único (department_id, alias_normalized)
        db.rollback()
        raise Conflict(RETRY) from e

    batch.status = "confirmado"
    batch.plan_id = plan.id
    batch.resolved_at = utcnow()
    batch.report = _report(prev, dates.warnings)
    batch.storage_key, batch.size_bytes, batch.mime_type = original.key, original.size, MIME[original.kind]
    log = audit.record(
        db,
        entity="import_batch",
        entity_id=batch.id,
        event="confirm",
        user_id=actor.id,
        diff={
            "status": ["preview", "confirmado"],
            "plan_id": [None, plan.id],
            "acciones": len(prev.actions),
            "duplicado_aceptado": duplicate.plan_id if duplicate else None,
            "omitidas_aceptadas": len(prev.skipped),
            "size_bytes": original.size,  # archivo original guardado (nunca su nombre)
            "sha256": original.sha256,
            "fecha_fin": as_json(decisions.end_date),
            "dias_prioridad": dates.days,
            "fechas_calculadas": dates.calculated,
            "fechas_ajustadas_al_fin": dates.capped,
            "fechas_despues_del_fin": dates.own_after_end,
        },
    )
    if plan.status == PlanStatus.ACTIVO:  # importado ya activo: un aviso por responsable con sus acciones
        notifications.on_plan_activated(db, plan=plan, actor_id=actor.id, log=log)
    db.commit()
    return plan


def _save_aliases(db: Session, actor: User, department_id: int, new_aliases: Mapping[str, int | None]) -> None:
    """Alias elegidos (los "sin responsable" no se guardan). Uno existente que apuntaba a alguien que ya no puede ser
    responsable se reapunta."""
    for alias, uid in new_aliases.items():
        if uid is None:
            continue
        row = db.scalar(
            select(ResponsibleAlias).where(
                ResponsibleAlias.department_id == department_id, ResponsibleAlias.alias_normalized == alias
            )
        )
        if row is None:
            row = ResponsibleAlias(department_id=department_id, alias_normalized=alias, user_id=uid)
            db.add(row)
            db.flush()
            diff = {"department_id": [None, department_id], "alias": [None, alias], "user_id": [None, uid]}
            audit.record(db, entity="responsible_alias", entity_id=row.id, event="create", user_id=actor.id, diff=diff)
        elif row.user_id != uid:
            diff = {"user_id": [row.user_id, uid]}
            row.user_id = uid
            audit.record(db, entity="responsible_alias", entity_id=row.id, event="update", user_id=actor.id, diff=diff)


def discard(db: Session, actor: User, batch_id: int) -> None:
    """Descarta la vista previa: no deja plan ni alias."""
    ensure_can_import(actor)
    batch = _lock_own_batch(db, actor, batch_id)
    batch.status = "descartado"
    batch.resolved_at = utcnow()
    audit.record(
        db,
        entity="import_batch",
        entity_id=batch.id,
        event="discard",
        user_id=actor.id,
        diff={"status": ["preview", "descartado"]},
    )
    db.commit()


# ---------- archivo original ----------


def _original_batch(db: Session, plan_id: int) -> ImportBatch | None:
    """El lote confirmado del plan, si guardó el archivo original (las importaciones anteriores a la fase 5 no)."""
    return db.scalar(
        select(ImportBatch)
        .where(ImportBatch.plan_id == plan_id, ImportBatch.status == "confirmado", ImportBatch.storage_key.is_not(None))
        .order_by(ImportBatch.id.desc())
        .limit(1)
    )


def can_download_original(db: Session, actor: User, plan: Plan) -> bool:
    """Para el detalle del plan: hay archivo original y el actor puede descargarlo."""
    return p.can_download_original_file(actor_of(actor)) and _original_batch(db, plan.id) is not None


def open_original(db: Session, actor: User, plan_id: int) -> Download:
    """Descarga del archivo original: plan fuera de alcance 404 (como `plans.get`); sin permiso 403; sin archivo 404.
    Registra la descarga (con commit)."""
    plan = db.get(Plan, plan_id)
    a = actor_of(actor)
    if plan is None or not p.can_view_department(a, plan.department_id):
        raise NotFound("Plan no encontrado")
    if not p.can_download_original_file(a):
        raise Forbidden("Solo un aprobador puede descargar el archivo original")
    batch = _original_batch(db, plan.id)
    if batch is None or not storage.exists(batch.storage_key):
        raise NotFound(NO_ORIGINAL)
    audit.record(
        db, entity="import_batch", entity_id=batch.id, event="download", user_id=actor.id, diff={"plan_id": plan.id}
    )
    db.commit()
    name = safe_display_name(batch.file_name, KIND_BY_MIME[batch.mime_type])  # el de la fase 4 no está saneado
    return Download(path=storage.path_for(batch.storage_key), mime_type=batch.mime_type, file_name=name)

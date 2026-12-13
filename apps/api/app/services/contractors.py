"""Contratistas (docs/reglas-negocio.md §11): ficha, lista, activar/desactivar y contratos.

- Ven el módulo los aprobadores, los gestores y los revisores de contratistas (`can_view_contractors`); quien no lo
  ve recibe 403 en la lista y 404 en un contratista. Editan los aprobadores y los gestores (`can_edit_contractors`).
- Nada se borra: un contratista se desactiva (y se reactiva). Uno inactivo no se edita ni recibe contratos (409).
- La empresa no se repite (`name_key`, sin tildes ni mayúsculas): 409.
- Contratos: solo PDF (tipo por contenido), con número y vigencia (fin ≥ inicio). Los ven los aprobadores, los
  gestores y los revisores del tema Legal (`can_view_contracts`); cada descarga queda en audit_log. Archivo con
  `storage.stage`/`keep` (archivo → BD) y nunca el nombre original en audit_log.
- Toda escritura deja su entrada en audit_log en la misma transacción.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any, BinaryIO

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import storage
from app.config import get_settings, utcnow
from app.domain import contractors as dom
from app.domain import permissions as p
from app.domain.contractors import ContractorRuleError, RiskLevel, Scope
from app.file_types import MIME, FileKind, safe_display_name
from app.models import Contractor, ContractorCategory, ContractorContract, User
from app.services import audit, contractor_commitments
from app.services.actors import actor_of
from app.services.auth import EMAIL_RE, normalize_email
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.evidences import Download

NOT_FOUND = "Contratista no encontrado"
CONTRACT_NOT_FOUND = "Contrato no encontrado"
INACTIVE = "El contratista está inactivo: reactívalo antes de cambiarlo"
FILE_MISSING = "El archivo del contrato no está disponible"
CONTRACT_KINDS = frozenset({FileKind.PDF})
MAX_NUMBER_LEN = 60

# Campos de la ficha que no son texto libre.
ENUM_FIELDS = {"activity_scope": Scope, "risk_level": RiskLevel}
OTHER_FIELDS = ("uses_subcontractors",)
FICHA_FIELDS = (*dom.TEXT_FIELDS, *dom.INT_FIELDS, *ENUM_FIELDS, *OTHER_FIELDS)


# Datos personales de la ficha (reglas-negocio §11.2): audit_log no se borra, así que solo registra que cambiaron,
# nunca el valor (ni el anterior ni el nuevo). Los datos de la empresa conservan sus valores.
PERSONAL_FIELDS = frozenset({"contact_name", "phone", "email", "legal_representative", "tax_id"})
CHANGED = "cambió"


def _diff_entry(field: str, before: Any, after: Any) -> Any:
    return CHANGED if field in PERSONAL_FIELDS else [before, after]


def duplicate_message() -> str:
    return "Ya existe un contratista con esa empresa o nombre comercial"


# ---------- validación ----------


def clean_field(field: str, value: Any) -> Any:
    """Un campo de la ficha validado (o `Invalid`, en español y sin el valor)."""
    try:
        if field in dom.TEXT_FIELDS:
            text = dom.clean_text(value, field)
            if field == "email" and text is not None:
                text = normalize_email(text)
                if not EMAIL_RE.match(text):
                    raise ContractorRuleError("Correo no válido")
            return text
        if field in dom.INT_FIELDS:
            return dom.clean_workers(value)
        if field in ENUM_FIELDS:
            return None if value is None else ENUM_FIELDS[field](value).value
        if field == "uses_subcontractors":
            if value is not None and not isinstance(value, bool):
                raise ContractorRuleError("Indica sí o no")
            return value
    except ContractorRuleError as e:
        raise Invalid(str(e)) from e
    except ValueError as e:  # valor fuera de la lista (alcance, riesgo)
        raise Invalid("Valor no válido") from e
    raise ValueError(field)  # programación: campo desconocido


def _clean_categories(values: Any) -> list[str]:
    try:
        return [c.value for c in dom.clean_categories(values)]
    except ContractorRuleError as e:
        raise Invalid(str(e)) from e


def _required_name(fields: dict[str, Any]) -> str:
    name = fields.get("name")
    if not name:
        raise Invalid("La empresa o nombre comercial es obligatoria")
    return name


# ---------- permisos y consulta ----------


def _require(allowed: bool) -> None:
    if not allowed:
        raise Forbidden


def ensure_can_view(actor: User) -> p.Actor:
    a = actor_of(actor)
    _require(p.can_view_contractors(a))
    return a


def ensure_can_edit(actor: User) -> p.Actor:
    a = actor_of(actor)
    _require(p.can_edit_contractors(a))
    return a


def categories_of(c: Contractor) -> list[str]:
    have = {x.category for x in c.categories}
    return [cat.value for cat in dom.Category if cat.value in have]


def list_contractors(db: Session, actor: User, *, include_inactive: bool = False) -> list[Contractor]:
    ensure_can_view(actor)
    q = select(Contractor).order_by(Contractor.name, Contractor.id)
    if not include_inactive:
        q = q.where(Contractor.active.is_(True))
    return list(db.scalars(q))


def get(db: Session, actor: User, contractor_id: int) -> Contractor:
    """404 también para quien no ve el módulo (no revela que exista)."""
    c = db.get(Contractor, contractor_id)
    if c is None or not p.can_view_contractors(actor_of(actor)):
        raise NotFound(NOT_FOUND)
    return c


def _lock(db: Session, c: Contractor) -> Contractor:
    db.refresh(c, with_for_update=True)
    return c


def _ensure_active(c: Contractor) -> None:
    if not c.active:
        raise Conflict(INACTIVE)


def lock_id(db: Session, contractor_id: int) -> Contractor:
    """Cerrojo del contratista como **primera** lectura tras un `rollback`: en REPEATABLE READ la foto de la
    transacción se toma en la primera lectura sin bloqueo, así que todo lo que se lea después ya ve lo que otro confirmó
    mientras se esperaba el cerrojo (archivos subidos, envíos nuevos)."""
    return db.scalars(
        select(Contractor)
        .where(Contractor.id == contractor_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


# Para el cuestionario (contractor_answers): mismo cerrojo y misma regla de «activo».
lock = _lock
ensure_active = _ensure_active


def _name_taken(db: Session, key: str, *, exclude_id: int | None = None) -> bool:
    found = db.scalar(select(Contractor.id).where(Contractor.name_key == key))
    return found is not None and found != exclude_id


def snapshot(c: Contractor) -> dict[str, Any]:
    """Valores de la ficha para el diff de audit_log (sin archivos)."""
    return {f: getattr(c, f) for f in FICHA_FIELDS}


# ---------- alta y cambios ----------


def build(fields: dict[str, Any], categories: list[str], *, created_by: int) -> Contractor:
    """Contratista nuevo (sin guardar) con el cuestionario vigente. `fields` ya validados con `clean_field`."""
    name = _required_name(fields)
    c = Contractor(
        **{f: fields.get(f) for f in FICHA_FIELDS},
        name_key=dom.normalize_key(name),
        active=True,
        template_code=dom.TEMPLATE_CODE,
        template_version=dom.TEMPLATE_VERSION,
        created_by=created_by,
    )
    c.categories = [ContractorCategory(category=cat) for cat in categories]
    return c


def creation_diff(c: Contractor, categories: list[str]) -> dict[str, Any]:
    diff: dict[str, Any] = {f: _diff_entry(f, None, v) for f, v in snapshot(c).items() if v is not None}
    diff["categorias"] = [[], categories]
    diff["cuestionario"] = [None, f"{c.template_code} v{c.template_version}"]
    return diff


def create(db: Session, actor: User, fields: dict[str, Any], categories: list[str]) -> Contractor:
    ensure_can_edit(actor)
    clean = {f: clean_field(f, v) for f, v in fields.items()}
    cats = _clean_categories(categories)
    c = build(clean, cats, created_by=actor.id)
    if _name_taken(db, c.name_key):
        raise Conflict(duplicate_message())
    db.add(c)
    try:
        db.flush()
    except IntegrityError as e:  # otro proceso la registró entre el SELECT y el INSERT
        db.rollback()
        raise Conflict(duplicate_message()) from e
    audit.record(db, entity="contractor", entity_id=c.id, event="create", user_id=actor.id, diff=creation_diff(c, cats))
    db.commit()
    return c


def update(
    db: Session,
    actor: User,
    c: Contractor,
    fields: dict[str, Any],
    categories: list[str] | None = None,
    *,
    today: date,
) -> Contractor:
    """Cambia los campos dados (los demás no se tocan). Un campo en None lo vacía (salvo la empresa)."""
    ensure_can_edit(actor)
    clean = {f: clean_field(f, v) for f, v in fields.items()}
    if "name" in clean:
        _required_name(clean)
    cats = _clean_categories(categories) if categories is not None else None
    _lock(db, c)
    _ensure_active(c)

    diff: dict[str, Any] = {}
    for f, v in clean.items():
        if getattr(c, f) != v:
            diff[f] = _diff_entry(f, getattr(c, f), v)
    before_cats = categories_of(c)
    if cats is not None and cats != before_cats:
        diff["categorias"] = [before_cats, cats]
    if not diff:
        return c
    if "name" in diff:
        key = dom.normalize_key(clean["name"])
        if _name_taken(db, key, exclude_id=c.id):
            raise Conflict(duplicate_message())
        c.name_key = key
    for f in clean:
        if f in diff:
            setattr(c, f, clean[f])
    if "categorias" in diff:
        c.categories = [
            next((x for x in c.categories if x.category == cat), None) or ContractorCategory(category=cat)
            for cat in cats or []
        ]
    audit.record(db, entity="contractor", entity_id=c.id, event="update", user_id=actor.id, diff=diff)
    db.flush()
    db.refresh(c)  # categorías y ficha nuevas para decidir qué compromisos ya no aplican (§11.10)
    contractor_commitments.on_contractor_changed(db, actor, c, today=today)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise Conflict(duplicate_message()) from e
    db.refresh(c)
    return c


def set_active(db: Session, actor: User, c: Contractor, active: bool, *, today: date) -> Contractor:
    """Desactivar o reactivar (nada se borra). Idempotente."""
    ensure_can_edit(actor)
    _lock(db, c)
    if c.active == active:
        return c
    c.active = active
    audit.record(
        db,
        entity="contractor",
        entity_id=c.id,
        event="reactivate" if active else "deactivate",
        user_id=actor.id,
        diff={"active": [not active, active]},
    )
    if not active:  # sus compromisos abiertos se cancelan (§11.10)
        contractor_commitments.on_contractor_changed(db, actor, c, today=today)
    db.commit()
    return c


# ---------- contratos ----------


@dataclass(frozen=True)
class ContractIn:
    number: str
    start_date: date
    end_date: date


def _clean_contract(data: ContractIn) -> ContractIn:
    number = " ".join((data.number or "").split())
    if not number:
        raise Invalid("Indica el número del contrato")
    if len(number) > MAX_NUMBER_LEN:
        raise Invalid(f"El número del contrato admite como máximo {MAX_NUMBER_LEN} caracteres")
    if data.end_date < data.start_date:
        raise Invalid("La fecha de fin del contrato no puede ser anterior a la de inicio")
    return ContractIn(number, data.start_date, data.end_date)


def _contract_diff(k: ContractorContract) -> dict[str, Any]:
    """Para audit_log: nunca el nombre del archivo (puede traer datos personales)."""
    return {
        "contractor_id": k.contractor_id,
        "number": k.number,
        "start_date": k.start_date.isoformat(),
        "end_date": k.end_date.isoformat(),
        "mime_type": k.mime_type,
        "size_bytes": k.size_bytes,
        "sha256": k.sha256,
    }


def add_contract(
    db: Session, actor: User, contractor_id: int, src: BinaryIO, file_name: str | None, data: ContractIn
) -> ContractorContract:
    """Lo sube la empresa (aprobadores y gestores). Con commit; el archivo se guarda antes que la fila."""
    ensure_can_edit(actor)
    c = get(db, actor, contractor_id)
    _ensure_active(c)
    clean = _clean_contract(data)
    with storage.stage(src, max_bytes=get_settings().evidence_max_bytes, allowed=CONTRACT_KINDS) as staged:
        _lock(db, c)
        _ensure_active(c)
        k = ContractorContract(
            contractor_id=c.id,
            number=clean.number,
            start_date=clean.start_date,
            end_date=clean.end_date,
            file_name=safe_display_name(file_name, staged.kind),
            storage_key=staged.key,
            mime_type=MIME[staged.kind],
            size_bytes=staged.size,
            sha256=staged.sha256,
            uploaded_by=actor.id,
            uploaded_at=utcnow(),
        )
        db.add(k)
        db.flush()
        audit.record(
            db, entity="contractor_contract", entity_id=k.id, event="create", user_id=actor.id, diff=_contract_diff(k)
        )
        db.commit()
        staged.keep()
    db.refresh(c)
    return k


def can_view_contracts(actor: User) -> bool:
    return p.can_view_contracts(actor_of(actor))


def open_contract(db: Session, actor: User, contract_id: int) -> Download:
    """Descarga: fuera del módulo 404; dentro sin permiso 403. Cada descarga queda en audit_log (con commit)."""
    a = actor_of(actor)
    k = db.get(ContractorContract, contract_id)
    if k is None or not p.can_view_contractors(a):
        raise NotFound(CONTRACT_NOT_FOUND)
    if not p.can_view_contracts(a):
        raise Forbidden("Solo los gestores, los aprobadores y los revisores del tema Legal ven los contratos")
    if not storage.exists(k.storage_key):
        raise NotFound(FILE_MISSING)
    audit.record(
        db,
        entity="contractor_contract",
        entity_id=k.id,
        event="download",
        user_id=actor.id,
        diff={"contractor_id": k.contractor_id},
    )
    db.commit()
    return Download(path=storage.path_for(k.storage_key), mime_type=k.mime_type, file_name=k.file_name)

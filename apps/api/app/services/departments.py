"""Departamentos: el admin los crea, edita y desactiva; cada cambio deja diff en audit_log.

Listado: el admin ve el catálogo completo (incluidos inactivos) porque lo gestiona y asigna membresías (sus planes
los ve como Aprobador, `can_view_all_departments`). Los demás ven los departamentos activos que `can_view_department`
les permite.

Guarda: no se desactiva un departamento con planes en borrador o activos, ni con acciones abiertas (409 con la
lista). Orden de bloqueos: departamento -> sus planes -> sus acciones (el de plans.py y actions.py).
"""

from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain import permissions as p
from app.domain.condition import DEFAULT_WARN_DAYS
from app.domain.departments import INDICATOR_KINDS, DepartmentKind
from app.domain.plans import OPEN_ACTION_STATUSES, PlanStatus
from app.models import Action, Department, Plan, User
from app.services import audit
from app.services.actors import actor_of
from app.services.errors import Conflict, Forbidden, Invalid, NotFound

FIELDS = ("code", "name", "site", "warn_days", "active", "kind")  # kind: tablero de áreas o de infraestructura


def _require_manage(actor: User) -> None:
    if not p.can_manage_departments(actor_of(actor)):
        raise Forbidden


def _clean(field: str, value: object) -> object:
    if field == "code":
        code = str(value).strip().upper()
        if not code:
            raise Invalid("El código es obligatorio")
        return code
    if field == "name":
        name = str(value).strip()
        if not name:
            raise Invalid("El nombre es obligatorio")
        return name
    if field == "site":
        return (str(value).strip() or None) if value is not None else None
    if field == "kind":
        if value not in {k.value for k in INDICATOR_KINDS}:  # «contratistas» lo pone solo el sistema (§11.10)
            raise Invalid("El tipo debe ser áreas o infraestructura")
        return str(value)
    return value


def _ensure_code_free(db: Session, code: str, exclude_id: int | None = None) -> None:
    existing = db.scalar(select(Department.id).where(Department.code == code))
    if existing is not None and existing != exclude_id:
        raise Conflict(f"Ya existe un departamento con el código {code}")


def _flush(db: Session, code: str) -> None:
    try:
        db.flush()
    except IntegrityError as e:  # otro proceso usó el código entre el SELECT y el INSERT/UPDATE
        db.rollback()
        raise Conflict(f"Ya existe un departamento con el código {code}") from e


def ensure_no_open_work(db: Session, dept: Department) -> None:
    """Para desactivar `dept`. Bloquea sus planes (una reapertura o un alta de acción simultánea espera)."""
    plans = db.scalars(select(Plan).where(Plan.department_id == dept.id).order_by(Plan.id).with_for_update()).all()
    open_plans = [pl for pl in plans if pl.status != PlanStatus.CERRADO]
    titles = {pl.id: pl.title for pl in plans}
    open_actions = db.scalars(
        select(Action)
        .where(Action.plan_id.in_(titles), Action.status.in_(OPEN_ACTION_STATUSES))
        .order_by(Action.plan_id, Action.seq)
        .with_for_update()
    ).all()
    if open_plans or open_actions:
        raise Conflict(
            f"El departamento tiene {len(open_plans)} planes sin cerrar y {len(open_actions)} acciones abiertas. "
            "Ciérralos antes de desactivarlo.",
            acciones=[
                {"id": a.id, "plan_id": a.plan_id, "plan": titles[a.plan_id], "seq": a.seq} for a in open_actions
            ],
            planes=[{"id": pl.id, "titulo": pl.title, "estado": pl.status} for pl in open_plans],
        )


def list_visible(db: Session, actor: User) -> list[Department]:
    a = actor_of(actor)
    depts = db.scalars(select(Department).order_by(Department.code)).all()
    if p.can_manage_departments(a):
        return list(depts)
    return [d for d in depts if d.active and p.can_view_department(a, d.id)]


def create(
    db: Session,
    actor: User,
    *,
    code: str,
    name: str,
    site: str | None = None,
    warn_days: int = DEFAULT_WARN_DAYS,
    kind: str = DepartmentKind.AREAS.value,
) -> Department:
    _require_manage(actor)
    given = {"code": code, "name": name, "site": site, "warn_days": warn_days, "kind": kind}
    values = {f: _clean(f, v) for f, v in given.items()}
    _ensure_code_free(db, values["code"])
    dept = Department(**values, active=True)
    db.add(dept)
    _flush(db, values["code"])
    audit.record(
        db,
        entity="department",
        entity_id=dept.id,
        event="create",
        user_id=actor.id,
        diff={**{f: [None, v] for f, v in values.items()}, "active": [None, True]},
    )
    db.commit()
    return dept


def update(db: Session, actor: User, dept_id: int, changes: Mapping[str, object]) -> Department:
    """`changes` solo con los campos enviados (FIELDS). Sin cambios efectivos no se audita nada."""
    _require_manage(actor)
    dept = db.get(Department, dept_id, with_for_update=True, populate_existing=True)
    if dept is None:
        raise NotFound("Departamento no encontrado")
    diff: dict[str, list] = {}
    for field in FIELDS:
        if field in changes and (value := _clean(field, changes[field])) != getattr(dept, field):
            diff[field] = [getattr(dept, field), value]
    if not diff:
        return dept
    if "kind" in diff and dept.kind == DepartmentKind.CONTRATISTAS:
        raise Conflict("El tipo del departamento de compromisos de contratistas lo maneja el sistema")
    if diff.get("active") == [True, False]:
        ensure_no_open_work(db, dept)
    if "code" in diff:
        _ensure_code_free(db, diff["code"][1], exclude_id=dept.id)
    for field, (_, value) in diff.items():
        setattr(dept, field, value)
    _flush(db, dept.code)
    audit.record(db, entity="department", entity_id=dept.id, event="update", user_id=actor.id, diff=diff)
    db.commit()
    return dept

"""Convierte un `User` de BD en el `Actor` puro que evalúa app/domain/permissions.py."""

from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.domain.contractors import Topic
from app.domain.departments import DepartmentKind
from app.domain.permissions import Actor, DeptRole, GlobalRole
from app.models import Department, User

_CONTRACTOR_DEPTS = "contractor_department_ids"


def contractor_department_ids(db: Session | None) -> frozenset[int]:
    """Ids de los departamentos de compromisos de contratistas (§11.10), guardados en la sesión: el tipo no lo cambia
    nadie a mano y quien crea uno llama a `forget_contractor_departments`."""
    if db is None:
        return frozenset()
    cached = db.info.get(_CONTRACTOR_DEPTS)
    if cached is None:
        query = select(Department.id).where(Department.kind == DepartmentKind.CONTRATISTAS.value)
        cached = db.info[_CONTRACTOR_DEPTS] = frozenset(db.scalars(query))
    return cached


def forget_contractor_departments(db: Session) -> None:
    db.info.pop(_CONTRACTOR_DEPTS, None)


def actor_of(
    user: User,
    *,
    global_role: str | None = None,
    memberships: Mapping[int, str] | None = None,
    active: bool | None = None,
) -> Actor:
    """El actor tal como es, o como quedaría con los cambios dados (para evaluar un cambio antes de aplicarlo)."""
    if memberships is None:
        memberships = {m.department_id: m.role for m in user.memberships}
    return Actor(
        global_role=GlobalRole(global_role if global_role is not None else user.global_role),
        memberships={dept_id: DeptRole(role) for dept_id, role in memberships.items()},
        active=user.active if active is None else active,
        contractor_manager=bool(user.contractor_manager),
        contractor_reviewer=bool(user.contractor_reviewer),
        reviewer_topics=frozenset(Topic(t.topic) for t in user.reviewer_topics),
        contractor_department_ids=contractor_department_ids(object_session(user)),
    )

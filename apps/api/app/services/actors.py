"""Convierte un `User` de BD en el `Actor` puro que evalúa app/domain/permissions.py."""

from collections.abc import Mapping

from app.domain.contractors import Topic
from app.domain.permissions import Actor, DeptRole, GlobalRole
from app.models import User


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
    )

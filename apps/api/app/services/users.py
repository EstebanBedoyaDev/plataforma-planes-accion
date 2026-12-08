"""Gestión de usuarios (docs/reglas-negocio.md §2.1): permisos de app/domain/permissions.py más las guardas que
necesitan la BD.

- Alta por invitación: el usuario nace sin contraseña y con un enlace de un solo uso (app/services/invitations.py).
- Guardas: no se desactiva ni se degrada al último admin activo; nadie se desactiva a sí mismo; no se desactiva,
  no se quita una membresía ni se cambia el rol global si la persona quedaría sin poder ser responsable de sus
  acciones abiertas (`can_be_responsible` sobre el actor resultante).
- Todo cambio de rol, membresía o estado activo deja diff en audit_log y revoca todas las sesiones del usuario
  (`revoke_all_sessions`) en la misma transacción.

Orden de bloqueos: primero las filas de admins activos (si el objetivo es admin), luego la del objetivo. Así dos
admins que se desactivan a la vez se serializan y el segundo ve que el otro ya es el último.
"""

from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import utcnow
from app.domain import permissions as p
from app.domain.permissions import Actor, DeptRole, GlobalRole
from app.domain.plans import OPEN_ACTION_STATUSES
from app.models import Action, ContractorTopicReviewer, Department, Plan, User, UserDepartment
from app.services import audit, invitations
from app.services.actors import actor_of
from app.services.auth import EMAIL_RE, normalize_email
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.sessions import revoke_all_sessions

LAST_ADMIN = "No se puede desactivar ni quitar el rol de administrador al último administrador activo"
SELF_DEACTIVATION = "No puedes desactivarte a ti mismo"


def _require(allowed: bool) -> None:
    if not allowed:
        raise Forbidden


def _lock_target(db: Session, target: User) -> dict[int, UserDepartment]:
    """Bloquea al objetivo y devuelve sus membresías leídas con bloqueo.

    En REPEATABLE READ una lectura sin bloqueo usa la instantánea de la primera lectura de la transacción (la de
    `get_user`), anterior al bloqueo; por eso todo lo que se decide después se lee con FOR UPDATE.
    """
    if target.global_role == GlobalRole.ADMIN:
        _active_admin_ids(db)
    db.refresh(target, with_for_update=True)
    rows = db.scalars(
        select(UserDepartment)
        .where(UserDepartment.user_id == target.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {m.department_id: m for m in rows}


def _locked_actor(target: User, current: Mapping[int, UserDepartment], **changes) -> Actor:
    changes.setdefault("memberships", {d: m.role for d, m in current.items()})
    return actor_of(target, **changes)


def _active_admin_ids(db: Session) -> list[int]:
    return list(
        db.scalars(
            select(User.id)
            .where(User.global_role == GlobalRole.ADMIN, User.active.is_(True))
            .order_by(User.id)
            .with_for_update()
        )
    )


def ensure_not_last_admin(db: Session, target: User) -> None:
    """Para desactivar o quitar el rol de admin a `target`. Cuenta los admins activos con bloqueo de fila."""
    if target.global_role != GlobalRole.ADMIN or not target.active:
        return
    if _active_admin_ids(db) == [target.id]:
        raise Conflict(LAST_ADMIN)


def ensure_keeps_open_actions(db: Session, target: User, resulting: Actor) -> None:
    """Las acciones abiertas de `target` deben seguir siendo asignables a él tras el cambio (`resulting`)."""
    rows = db.execute(
        select(Action.id, Action.plan_id, Action.seq, Plan.title, Plan.department_id)
        .join(Plan, Action.plan_id == Plan.id)
        .where(Action.responsible_id == target.id, Action.status.in_(OPEN_ACTION_STATUSES))
        .order_by(Action.id)
        .with_for_update(of=Action)  # una asignación simultánea no se cuela entre la guarda y el commit
    ).all()
    blocked = [r for r in rows if not p.can_be_responsible(resulting, r.department_id)]
    if blocked:
        raise Conflict(
            f"Esta persona es responsable de {len(blocked)} acciones abiertas que no podría conservar con este "
            "cambio. Reasígnalas antes.",
            acciones=[{"id": r.id, "plan_id": r.plan_id, "plan": r.title, "seq": r.seq} for r in blocked],
        )


def _valid_email(db: Session, email: str, *, exclude_id: int | None = None) -> str:
    email = normalize_email(email)
    if not EMAIL_RE.match(email):
        raise Invalid("Correo no válido")
    existing = db.scalar(select(User.id).where(User.email == email))
    if existing is not None and existing != exclude_id:
        raise Conflict(f"Ya existe un usuario con el correo {email}")
    return email


def _valid_name(full_name: str) -> str:
    name = full_name.strip()
    if not name:
        raise Invalid("El nombre es obligatorio")
    return name[:160]


def _active_departments(db: Session, dept_ids: set[int]) -> None:
    for dept_id in sorted(dept_ids):
        dept = db.get(Department, dept_id)
        if dept is None or not dept.active:
            raise Invalid(f"El departamento {dept_id} no existe o está inactivo")


def _memberships_diff(memberships: Mapping[int, str]) -> dict[str, str]:
    return {str(k): str(v) for k, v in sorted(memberships.items())}


def _revoke(db: Session, target: User, actor: User, motivo: str) -> None:
    revoke_all_sessions(db, target.id, actor_id=actor.id, motivo=motivo)


def _commit(db: Session, target: User) -> User:
    db.commit()
    db.refresh(target)  # expire_on_commit=False: recarga membresías para la respuesta
    return target


# ---------- consulta ----------


def _hidden_from(actor: User, target: User) -> bool:
    """Las cuentas de administrador solo las ve otro administrador (decisión del cliente, 2026-11-29)."""
    return target.global_role == GlobalRole.ADMIN and actor.global_role != GlobalRole.ADMIN


def list_users(db: Session, actor: User) -> list[User]:
    _require(p.can_manage_users(actor_of(actor)))
    users = db.scalars(select(User).order_by(User.full_name, User.id))
    return [u for u in users if not _hidden_from(actor, u)]


def get_user(db: Session, actor: User, user_id: int) -> User:
    """También la usan todas las acciones sobre un usuario: un admin, para quien no es admin, no existe (404)."""
    _require(p.can_manage_users(actor_of(actor)))
    user = db.get(User, user_id)
    if user is None or _hidden_from(actor, user):
        raise NotFound("Usuario no encontrado")
    return user


# ---------- alta ----------


def create_user(
    db: Session,
    actor: User,
    *,
    email: str,
    full_name: str,
    global_role: str,
    memberships: Mapping[int, str],
) -> tuple[User, str, datetime]:
    """Crea el usuario sin contraseña y su invitación. Devuelve (usuario, token, vence). Con commit."""
    a = actor_of(actor)
    role = GlobalRole(global_role)
    mems = {int(k): DeptRole(v) for k, v in memberships.items()}
    _require(p.can_manage_user(a, Actor(role, mems)))
    _require(role == GlobalRole.USUARIO or p.can_assign_global_role(a, role))
    _require(all(p.can_assign_dept_role(a, r) for r in mems.values()))

    email = _valid_email(db, email)
    name = _valid_name(full_name)
    _active_departments(db, set(mems))

    user = User(email=email, full_name=name, password_hash=None, global_role=role.value)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as e:  # otro proceso lo creó entre el SELECT y el INSERT
        db.rollback()
        raise Conflict(f"Ya existe un usuario con el correo {email}") from e
    for dept_id, r in mems.items():
        db.add(UserDepartment(user_id=user.id, department_id=dept_id, role=r.value))
    audit.record(
        db,
        entity="user",
        entity_id=user.id,
        event="create",
        user_id=actor.id,
        diff={
            "email": [None, email],
            "full_name": [None, name],
            "global_role": [None, role.value],
            "departamentos": [{}, _memberships_diff(mems)],
        },
    )
    token, expires_at = invitations.issue(db, user, actor_id=actor.id)
    return _commit(db, user), token, expires_at


# ---------- cambios ----------


def update_user(
    db: Session,
    actor: User,
    target: User,
    *,
    full_name: str | None = None,
    email: str | None = None,
    global_role: str | None = None,
) -> User:
    """Nombre, correo y rol global. Cambiar el rol global solo lo hace el admin; revoca las sesiones."""
    a = actor_of(actor)
    _require(p.can_manage_users(a))
    current = _lock_target(db, target)
    _require(p.can_manage_user(a, _locked_actor(target, current)))

    new_role = GlobalRole(global_role) if global_role is not None else None
    if new_role == target.global_role:
        new_role = None
    if new_role is not None:
        _require(p.can_assign_global_role(a, new_role))
        _require(p.can_manage_user(a, _locked_actor(target, current, global_role=new_role)))

    changes: dict[str, list] = {}
    if full_name is not None and (name := _valid_name(full_name)) != target.full_name:
        changes["full_name"] = [target.full_name, name]
    if email is not None and (new_email := _valid_email(db, email, exclude_id=target.id)) != target.email:
        changes["email"] = [target.email, new_email]

    if new_role is not None:
        if new_role != GlobalRole.ADMIN:
            ensure_not_last_admin(db, target)
        ensure_keeps_open_actions(db, target, _locked_actor(target, current, global_role=new_role))

    if changes:
        for field, (_, value) in changes.items():
            setattr(target, field, value)
        audit.record(db, entity="user", entity_id=target.id, event="update", user_id=actor.id, diff=changes)
    if new_role is not None:
        audit.record(
            db,
            entity="user",
            entity_id=target.id,
            event="role_change",
            user_id=actor.id,
            diff={"global_role": [target.global_role, new_role.value]},
        )
        target.global_role = new_role.value
        _fit_contractor_access(db, actor, target)
        _revoke(db, target, actor, "cambio_rol")
    try:
        return _commit(db, target)
    except IntegrityError as e:  # otro proceso tomó el correo entre la comprobación y el commit
        db.rollback()
        raise Conflict(f"Ya existe un usuario con el correo {changes['email'][1]}") from e


def set_memberships(db: Session, actor: User, target: User, memberships: Mapping[int, str]) -> User:
    """Reemplaza las membresías de `target` por `memberships` ({department_id: rol})."""
    a = actor_of(actor)
    _require(p.can_manage_users(a))
    current = _lock_target(db, target)
    _require(p.can_manage_user(a, _locked_actor(target, current)))

    before = {dept_id: m.role for dept_id, m in current.items()}
    after = {int(k): DeptRole(v).value for k, v in memberships.items()}
    if before == after:
        return target
    changed = {d for d in before.keys() | after.keys() if before.get(d) != after.get(d)}
    touched_roles = {before[d] for d in changed if d in before} | {after[d] for d in changed if d in after}
    _require(all(p.can_assign_dept_role(a, DeptRole(r)) for r in touched_roles))
    _active_departments(db, {d for d in changed if d in after})
    ensure_keeps_open_actions(db, target, _locked_actor(target, current, memberships=after))

    for dept_id in changed:
        if dept_id not in after:
            db.delete(current[dept_id])
        elif dept_id in current:
            current[dept_id].role = after[dept_id]
        else:
            db.add(UserDepartment(user_id=target.id, department_id=dept_id, role=after[dept_id]))
    audit.record(
        db,
        entity="user",
        entity_id=target.id,
        event="memberships_change",
        user_id=actor.id,
        diff={"departamentos": [_memberships_diff(before), _memberships_diff(after)]},
    )
    _revoke(db, target, actor, "cambio_departamentos")
    return _commit(db, target)


def _fit_contractor_access(db: Session, actor: User, target: User) -> None:
    """Tras cambiar el rol global (reglas-negocio §11.1): un admin o un Aprobador no lleva marcas de contratistas, y
    quien deja de poder revisar sale de sus temas (si no, los recuperaría sin que nadie se los diera). Misma
    transacción y mismo orden de cerrojos que `set_contractor_flags` (usuario → temas)."""
    diff: dict[str, list] = {}
    if target.global_role in (GlobalRole.ADMIN, GlobalRole.COORDINADOR_PLANTA):
        for field in ("contractor_manager", "contractor_reviewer"):
            if getattr(target, field):
                diff[field] = [True, False]
                setattr(target, field, False)
    rows = list(
        db.scalars(
            select(ContractorTopicReviewer).where(ContractorTopicReviewer.user_id == target.id).with_for_update()
        )
    )
    if rows and not p.can_be_topic_reviewer(actor_of(target, memberships={})):
        diff["temas"] = [sorted(r.topic for r in rows), []]
        for r in rows:
            db.delete(r)
    if diff:
        audit.record(
            db, entity="user", entity_id=target.id, event="contractor_flags_change", user_id=actor.id, diff=diff
        )
        db.expire(target, ["reviewer_topics"])


def set_contractor_flags(db: Session, actor: User, target: User, *, manager: bool, reviewer: bool) -> User:
    """Marcas «Gestor de contratistas» y «Revisor de contratistas» (reglas-negocio §11): las da quien gestiona a la
    persona, nunca a un aprobador. Quitar la de revisor la saca de todos sus temas. Revoca sus sesiones."""
    a = actor_of(actor)
    _require(p.can_manage_users(a))
    current = _lock_target(db, target)
    _require(p.can_set_contractor_flags(a, _locked_actor(target, current)))
    diff: dict[str, list] = {}
    if bool(target.contractor_manager) != manager:
        diff["contractor_manager"] = [bool(target.contractor_manager), manager]
    if bool(target.contractor_reviewer) != reviewer:
        diff["contractor_reviewer"] = [bool(target.contractor_reviewer), reviewer]
    if not diff:
        return target
    if not reviewer:
        rows = list(
            db.scalars(
                select(ContractorTopicReviewer).where(ContractorTopicReviewer.user_id == target.id).with_for_update()
            )
        )
        if rows:
            diff["temas"] = [sorted(r.topic for r in rows), []]
            for r in rows:
                db.delete(r)
    target.contractor_manager = manager
    target.contractor_reviewer = reviewer
    audit.record(db, entity="user", entity_id=target.id, event="contractor_flags_change", user_id=actor.id, diff=diff)
    _revoke(db, target, actor, "cambio_permisos_contratistas")
    db.commit()
    db.expire(target, ["reviewer_topics"])
    db.refresh(target)
    return target


def deactivate(db: Session, actor: User, target: User) -> User:
    """Desactiva, revoca sus sesiones e invitaciones pendientes. Idempotente."""
    a = actor_of(actor)
    _require(p.can_manage_users(a))
    if actor.id == target.id:
        raise Conflict(SELF_DEACTIVATION)
    current = _lock_target(db, target)
    _require(p.can_manage_user(a, _locked_actor(target, current)))
    if not target.active:
        return target
    ensure_not_last_admin(db, target)
    ensure_keeps_open_actions(db, target, _locked_actor(target, current, active=False))

    target.active = False
    diff: dict = {"active": [True, False]}
    if revoked := invitations.revoke_pending(db, target.id, utcnow()):
        diff["invitaciones_revocadas"] = revoked
    audit.record(db, entity="user", entity_id=target.id, event="deactivate", user_id=actor.id, diff=diff)
    _revoke(db, target, actor, "desactivacion")
    return _commit(db, target)


def reactivate(db: Session, actor: User, target: User) -> User:
    a = actor_of(actor)
    _require(p.can_manage_users(a))
    current = _lock_target(db, target)
    _require(p.can_manage_user(a, _locked_actor(target, current)))
    if target.active:
        return target
    target.active = True
    audit.record(
        db, entity="user", entity_id=target.id, event="reactivate", user_id=actor.id, diff={"active": [False, True]}
    )
    _revoke(db, target, actor, "reactivacion")
    return _commit(db, target)


SELF_RESET = "Para tu propia contraseña usa «Cambiar mi contraseña» (en Mi cuenta)"


def reset_password(db: Session, actor: User, target: User, comment: str) -> tuple[str, datetime]:
    """Restablecer la contraseña de otra persona (reglas-negocio §8): borra el hash, revoca todas sus sesiones y emite
    un enlace de invitación nuevo de un solo uso (revoca los anteriores), en una transacción y con el comentario en
    audit_log. Devuelve (token, vence). El token nunca va al diff."""
    a = actor_of(actor)
    _require(p.can_manage_users(a))
    if actor.id == target.id:
        raise Conflict(SELF_RESET)
    current = _lock_target(db, target)
    _require(p.can_reset_password(a, _locked_actor(target, current), is_self=False))
    if not target.active:
        raise Conflict("El usuario está inactivo: reactívalo antes de restablecer su contraseña")
    if target.password_hash is None:
        raise Conflict("Este usuario aún no tiene contraseña: usa «Reemitir invitación»")
    target.password_hash = None
    audit.record(
        db, entity="user", entity_id=target.id, event="password_reset", user_id=actor.id, diff={"comentario": comment}
    )
    _revoke(db, target, actor, "restablecer_contrasena")
    token, expires_at = invitations.issue(db, target, actor_id=actor.id)
    db.commit()
    return token, expires_at


def reissue_invitation(db: Session, actor: User, target: User) -> tuple[str, datetime]:
    """Nuevo enlace (el anterior deja de valer) para quien aún no creó su contraseña. Devuelve (token, vence)."""
    a = actor_of(actor)
    _require(p.can_manage_users(a))
    current = _lock_target(db, target)
    _require(p.can_manage_user(a, _locked_actor(target, current)))
    if target.password_hash is not None:
        raise Conflict("Este usuario ya tiene contraseña: la invitación es solo para quien aún no la ha creado")
    if not target.active:
        raise Conflict("El usuario está inactivo")
    token, expires_at = invitations.issue(db, target, actor_id=actor.id)
    db.commit()
    return token, expires_at

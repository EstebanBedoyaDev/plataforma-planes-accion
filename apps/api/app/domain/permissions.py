"""Permisos por rol (docs/reglas-negocio.md §2.1 y §9). Puro, sin BD: el servicio arma el `Actor`.

- Coordinador de planta (global; en la interfaz, "Aprobador"): ve todos los departamentos, gestiona planes y
  acciones (salvo las propias), crea usuarios y asigna solo roles de departamento. Es el único que descarga el
  archivo original del importador.
- Gerencia (global): consulta todos los departamentos.
- Admin (global): gestiona departamentos y usuarios y asigna cualquier rol; ve los planes de un departamento
  solo si tiene membresía en él (para soporte se le da "consulta", que queda en audit_log). No aprueba (ver
  workflow.py) ni puede ser responsable de acciones.
- Roles de departamento (jefe, responsable, consulta): ven su departamento. El jefe además crea acciones en los
  planes de su departamento (`can_create_action`), pero no las edita después; al crearla puede elegirse a sí mismo
  como responsable (`can_self_assign`).
- Evidencias (§2.4): sube solo el responsable actual, con el plan activo y la acción pendiente o en progreso.
  Descargan (y ven el nombre del archivo) los coordinadores de planta, el responsable actual, quien la subió y el
  jefe del departamento, siempre que vean el departamento; el admin nunca. Los demás que ven el plan solo ven cuántas
  hay, su fecha y su estado. Retira una evidencia pendiente quien la subió, antes de enviarla a revisión.
Un actor inactivo no tiene ningún permiso.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from .condition import Status
from .plans import PlanStatus


class GlobalRole(StrEnum):
    ADMIN = "admin"
    COORDINADOR_PLANTA = "coordinador_planta"
    GERENCIA = "gerencia"
    USUARIO = "usuario"


class DeptRole(StrEnum):
    JEFE = "jefe"
    RESPONSABLE = "responsable"
    CONSULTA = "consulta"


@dataclass(frozen=True)
class Actor:
    global_role: GlobalRole
    memberships: Mapping[int, DeptRole] = field(default_factory=dict)  # department_id -> rol
    active: bool = True


# Roles que el coordinador de planta puede asignar; los globales solo los asigna el admin.
COORDINATOR_ASSIGNABLE_DEPT_ROLES = frozenset({DeptRole.RESPONSABLE, DeptRole.JEFE, DeptRole.CONSULTA})


def is_plant_coordinator(a: Actor) -> bool:
    return a.active and a.global_role == GlobalRole.COORDINADOR_PLANTA


def _is_admin(a: Actor) -> bool:
    return a.active and a.global_role == GlobalRole.ADMIN


def can_view_all_departments(a: Actor) -> bool:
    """Lectura de todos los departamentos (y del total de planta en indicadores): coordinador de planta y gerencia."""
    return a.active and a.global_role in (GlobalRole.COORDINADOR_PLANTA, GlobalRole.GERENCIA)


def can_view_department(a: Actor, department_id: int) -> bool:
    if not a.active:
        return False
    return can_view_all_departments(a) or department_id in a.memberships


def can_view_any_department(a: Actor) -> bool:
    """Hay algún departamento cuyos planes puede ver (menú "Planes")."""
    return can_view_all_departments(a) or (a.active and bool(a.memberships))


def can_manage_plans(a: Actor) -> bool:
    """Crear y editar planes, editar acciones e importar: solo el coordinador de planta (decidido, §2.1)."""
    return is_plant_coordinator(a)


def can_create_action(a: Actor, department_id: int) -> bool:
    """Crear acciones en un plan del departamento: el coordinador de planta (en cualquiera) o el jefe de ese
    departamento. El admin nunca, aunque tenga membresía de jefe (puede darse cualquier membresía)."""
    if not a.active or a.global_role == GlobalRole.ADMIN:
        return False
    return is_plant_coordinator(a) or a.memberships.get(department_id) == DeptRole.JEFE


def can_self_assign(a: Actor, department_id: int) -> bool:
    """Elegirse a sí mismo como responsable al crear una acción: solo el jefe de ese departamento (decisión del
    cliente, 2026-11-24). Para todos los demás sigue "nadie se asigna una acción a sí mismo"; el coordinador de
    planta tampoco (sus acciones las gestiona otro). La aprobación sigue siendo de otro aprobador (workflow.py)."""
    if not a.active or a.global_role in (GlobalRole.ADMIN, GlobalRole.COORDINADOR_PLANTA):
        return False  # un aprobador con membresía de jefe tampoco: sus acciones las gestiona otro aprobador
    return a.memberships.get(department_id) == DeptRole.JEFE


def can_download_original_file(a: Actor) -> bool:
    return is_plant_coordinator(a)


def can_manage_departments(a: Actor) -> bool:
    """Crear, editar y desactivar departamentos (catálogo; no da acceso a sus planes)."""
    return _is_admin(a)


def can_manage_users(a: Actor) -> bool:
    return _is_admin(a) or is_plant_coordinator(a)


def can_manage_user(a: Actor, target: Actor) -> bool:
    """Crear, editar o desactivar a `target`. El coordinador de planta solo a usuarios sin rol global."""
    if _is_admin(a):
        return True
    return is_plant_coordinator(a) and target.global_role == GlobalRole.USUARIO


def can_deactivate_user(a: Actor, target: Actor, *, is_self: bool) -> bool:
    """Desactivar a `target`: como `can_manage_user`, pero nadie se desactiva a sí mismo (§2.1). El último admin
    activo y las acciones abiertas los comprueba el servicio con la BD."""
    return not is_self and can_manage_user(a, target)


def can_reset_password(a: Actor, target: Actor, *, is_self: bool) -> bool:
    """Restablecer la contraseña de otra persona (reglas-negocio §8): quien puede gestionarla; nunca a sí mismo (para
    eso está «Cambiar mi contraseña», que pide la actual). Que esté activa y tenga contraseña lo decide el servicio."""
    return not is_self and can_manage_user(a, target)


def assignable_global_roles(a: Actor) -> set[GlobalRole]:
    return set(GlobalRole) if _is_admin(a) else set()


def assignable_dept_roles(a: Actor) -> set[DeptRole]:
    if _is_admin(a):
        return set(DeptRole)
    if is_plant_coordinator(a):
        return set(COORDINATOR_ASSIGNABLE_DEPT_ROLES)
    return set()


def can_assign_global_role(a: Actor, role: GlobalRole) -> bool:
    return role in assignable_global_roles(a)


def can_assign_dept_role(a: Actor, role: DeptRole) -> bool:
    return role in assignable_dept_roles(a)


def can_be_responsible(candidate: Actor, department_id: int) -> bool:
    """Ser responsable no es un rol: miembro activo del departamento (cualquier rol) o coordinador de planta.

    El admin nunca, aunque tenga membresía: la de soporte es solo de consulta.
    """
    if candidate.global_role == GlobalRole.ADMIN:
        return False
    return is_plant_coordinator(candidate) or (candidate.active and department_id in candidate.memberships)


def can_edit_action(a: Actor, *, actor_is_responsible: bool) -> bool:
    """Editar campos y reasignar. Las acciones propias del coordinador de planta las gestiona otro coordinador."""
    return can_manage_plans(a) and not actor_is_responsible


def must_assign_responsible_on_create(a: Actor) -> bool:
    """El responsable es obligatorio al crear para quien no podrá editar la acción después (el jefe): si no, la
    acción quedaría sin responsable hasta que un coordinador de planta la asigne. Para este es opcional (§2.1)."""
    return not can_edit_action(a, actor_is_responsible=False)


def can_update_progress(a: Actor, *, actor_is_responsible: bool) -> bool:
    """El avance (`progress_pct`) lo actualiza el responsable de la acción o quien puede editarla."""
    return a.active and (actor_is_responsible or can_edit_action(a, actor_is_responsible=False))


# Estados de la acción en los que se sube o se retira evidencia (antes de enviarla a revisión).
EVIDENCE_OPEN_STATUSES = frozenset({Status.PENDIENTE, Status.EN_PROGRESO})


def _evidence_window(action_status: str, plan_status: str) -> bool:
    return action_status in EVIDENCE_OPEN_STATUSES and plan_status == PlanStatus.ACTIVO


def can_upload_evidence(
    a: Actor, *, department_id: int, actor_is_responsible: bool, action_status: str, plan_status: str
) -> bool:
    """Solo el responsable actual (ni un coordinador de planta ni el jefe sobre una acción ajena), con el plan activo
    y la acción pendiente o en progreso. En revisión, completada o cancelada no se sube."""
    if not actor_is_responsible or a.global_role == GlobalRole.ADMIN:
        return False
    return can_view_department(a, department_id) and _evidence_window(action_status, plan_status)


def can_download_evidence(a: Actor, *, department_id: int, actor_is_responsible: bool, actor_is_uploader: bool) -> bool:
    """Descargar el archivo y ver su nombre: coordinador de planta, gerencia (decisión del cliente, 2026-11-16),
    responsable actual, quien la subió o jefe del departamento, y siempre que vea el departamento (quien perdió la
    membresía ya no). El admin nunca, aunque haya sido responsable o la haya subido. Consulta y otros miembros no
    (mínimo necesario: salud, maternidad)."""
    if a.global_role == GlobalRole.ADMIN or not can_view_department(a, department_id):
        return False
    return (
        is_plant_coordinator(a)
        or a.global_role == GlobalRole.GERENCIA
        or actor_is_responsible
        or actor_is_uploader
        or a.memberships.get(department_id) == DeptRole.JEFE
    )


def can_view_completion_note(a: Actor, *, department_id: int, actor_is_responsible: bool) -> bool:
    """La nota "Cómo se verificó" (decisión del cliente, 2026-11-28) se ve como las evidencias (§2.4): coordinador de
    planta, gerencia, responsable actual y jefe del departamento, si ven el departamento; nunca el admin. Puede colarse
    un dato personal pese al aviso del formulario: mínimo necesario."""
    return can_download_evidence(
        a, department_id=department_id, actor_is_responsible=actor_is_responsible, actor_is_uploader=False
    )


def can_withdraw_evidence(
    a: Actor,
    *,
    department_id: int,
    actor_is_uploader: bool,
    review_status: str,
    action_status: str,
    plan_status: str,
) -> bool:
    """Quien la subió retira una evidencia pendiente mientras la acción siga pendiente o en progreso (antes de
    enviarla a revisión) y vea el departamento. Una evidencia revisada (aprobada o rechazada) no se borra nunca."""
    if not actor_is_uploader or a.global_role == GlobalRole.ADMIN:
        return False
    return (
        can_view_department(a, department_id)
        and review_status == "pendiente"
        and _evidence_window(action_status, plan_status)
    )

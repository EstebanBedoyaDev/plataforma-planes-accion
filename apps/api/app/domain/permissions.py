"""Permisos por rol (docs/reglas-negocio.md §2.1 y §9). Puro, sin BD: el servicio arma el `Actor`.

- Aprobadores (`is_approver`): el coordinador de planta (global; en la interfaz, "Aprobador") y, desde la decisión
  del cliente del 2026-12-05, el admin. Ven todos los departamentos, gestionan planes, importan, crean y editan
  acciones (salvo las propias), marcan cumplidas, aprueban, rechazan, cancelan, reabren y reactivan (workflow.py),
  descargan el archivo original y ven evidencias y la nota «Cómo se verificó».
- Coordinador de planta: además crea usuarios y asigna solo roles de departamento, y puede ser responsable de
  acciones en cualquier departamento.
- Gerencia (global): consulta todos los departamentos.
- Admin (global): todo lo de un aprobador y además gestiona departamentos y usuarios y asigna cualquier rol. Es la
  cuenta de soporte: nunca es responsable de acciones (así no sube ni retira evidencias ni recibe avisos de
  responsable) y los avisos de aprobadores y los resúmenes van solo a coordinadores de planta y gerencia.
- Roles de departamento (jefe, responsable, consulta): ven su departamento. El jefe además crea acciones en los
  planes de su departamento (`can_create_action`), pero no las edita después; al crearla puede elegirse a sí mismo
  como responsable (`can_self_assign`).
- Evidencias (§2.4): sube solo el responsable actual, con el plan activo y la acción pendiente o en progreso.
  Descargan (y ven el nombre del archivo) los aprobadores, gerencia, el responsable actual, quien la subió y el
  jefe del departamento, siempre que vean el departamento. Los demás que ven el plan solo ven cuántas
  hay, su fecha y su estado. Retira una evidencia pendiente quien la subió, antes de enviarla a revisión.
- Contratistas (§11, fase 10): los ven los aprobadores, los gestores y los revisores de contratistas (marcas del
  usuario, no roles globales); los gestores y los aprobadores editan fichas, importan, suben contratos y responden;
  cada revisor revisa solo sus temas y los aprobadores, todos. Gerencia no los ve sin una marca.
Un actor inactivo no tiene ningún permiso.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from .condition import Status
from .contractors import Topic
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
    # Módulo de contratistas (§11): marcas del usuario y temas que tiene asignados como revisor.
    contractor_manager: bool = False
    contractor_reviewer: bool = False
    reviewer_topics: frozenset[Topic] = frozenset()
    # Departamentos de tipo «contratistas» (compromisos, §11.10): gerencia no los ve por ver todo (2026-12-08).
    contractor_department_ids: frozenset[int] = frozenset()


# Roles que el coordinador de planta puede asignar; los globales solo los asigna el admin.
COORDINATOR_ASSIGNABLE_DEPT_ROLES = frozenset({DeptRole.RESPONSABLE, DeptRole.JEFE, DeptRole.CONSULTA})


def is_plant_coordinator(a: Actor) -> bool:
    """Solo el rol `coordinador_planta`: gestión de usuarios limitada y responsable en cualquier departamento."""
    return a.active and a.global_role == GlobalRole.COORDINADOR_PLANTA


def is_approver(a: Actor) -> bool:
    """Quien actúa como Aprobador: el coordinador de planta y el admin (acceso total, decisión del cliente,
    2026-12-05). Nunca sobre sus propias acciones (`actor_is_responsible`, workflow.py)."""
    return a.active and a.global_role in (GlobalRole.COORDINADOR_PLANTA, GlobalRole.ADMIN)


def _is_admin(a: Actor) -> bool:
    return a.active and a.global_role == GlobalRole.ADMIN


def can_view_all_departments(a: Actor) -> bool:
    """Lectura de todos los departamentos (y del total de planta en indicadores): aprobadores y gerencia."""
    return is_approver(a) or (a.active and a.global_role == GlobalRole.GERENCIA)


def can_view_department(a: Actor, department_id: int) -> bool:
    """Los compromisos de contratistas (§11.10) solo los ven sus miembros, el Aprobador y gerencia con marca de
    contratistas: gerencia sin marca no (decisión del cliente, 2026-12-08)."""
    if not a.active:
        return False
    if department_id in a.memberships:
        return True
    if department_id in a.contractor_department_ids:
        return is_approver(a) or (can_view_all_departments(a) and (a.contractor_manager or a.contractor_reviewer))
    return can_view_all_departments(a)


def can_view_any_department(a: Actor) -> bool:
    """Hay algún departamento cuyos planes puede ver (menú "Planes")."""
    return can_view_all_departments(a) or (a.active and bool(a.memberships))


def can_manage_plans(a: Actor) -> bool:
    """Crear y editar planes, editar acciones e importar: los aprobadores (§2.1; el admin desde 2026-12-05)."""
    return is_approver(a)


def can_create_action(a: Actor, department_id: int) -> bool:
    """Crear acciones en un plan del departamento: un aprobador (en cualquiera) o el jefe de ese departamento."""
    if not a.active:
        return False
    return is_approver(a) or a.memberships.get(department_id) == DeptRole.JEFE


def can_self_assign(a: Actor, department_id: int) -> bool:
    """Elegirse a sí mismo como responsable al crear una acción: solo el jefe de ese departamento (decisión del
    cliente, 2026-11-24). Para todos los demás sigue "nadie se asigna una acción a sí mismo"; el coordinador de
    planta tampoco (sus acciones las gestiona otro). La aprobación sigue siendo de otro aprobador (workflow.py)."""
    if not a.active or a.global_role in (GlobalRole.ADMIN, GlobalRole.COORDINADOR_PLANTA):
        return False  # un aprobador con membresía de jefe tampoco: sus acciones las gestiona otro aprobador
    return a.memberships.get(department_id) == DeptRole.JEFE


def can_download_original_file(a: Actor) -> bool:
    return is_approver(a)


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

    El admin nunca, aunque tenga membresía (cualquier rol) y aunque actúe como Aprobador: es la cuenta de soporte.
    """
    if candidate.global_role == GlobalRole.ADMIN:
        return False
    return is_plant_coordinator(candidate) or (candidate.active and department_id in candidate.memberships)


def can_edit_action(a: Actor, *, actor_is_responsible: bool) -> bool:
    """Editar campos y reasignar: un aprobador. Las propias de un coordinador de planta las gestiona otro aprobador."""
    return can_manage_plans(a) and not actor_is_responsible


def must_assign_responsible_on_create(a: Actor) -> bool:
    """El responsable es obligatorio al crear para quien no podrá editar la acción después (el jefe): si no, la
    acción quedaría sin responsable hasta que un aprobador la asigne. Para los aprobadores es opcional (§2.1)."""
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
    """Descargar el archivo y ver su nombre: aprobadores (también el admin desde 2026-12-05), gerencia (decisión del
    cliente, 2026-11-16), responsable actual, quien la subió o jefe del departamento, y siempre que vea el
    departamento (quien perdió la membresía ya no). Consulta y otros miembros no (mínimo necesario: salud,
    maternidad)."""
    if not can_view_department(a, department_id):
        return False
    return (
        is_approver(a)
        or a.global_role == GlobalRole.GERENCIA
        or actor_is_responsible
        or actor_is_uploader
        or a.memberships.get(department_id) == DeptRole.JEFE
    )


def can_view_completion_note(a: Actor, *, department_id: int, actor_is_responsible: bool) -> bool:
    """La nota "Cómo se verificó" (decisión del cliente, 2026-11-28) se ve como las evidencias (§2.4): aprobadores,
    gerencia, responsable actual y jefe del departamento, si ven el departamento. Puede colarse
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


# ---------- Contratistas (reglas-negocio §11, fase 10) ----------


def can_view_mail_health(a: Actor) -> bool:
    """Alerta «Los correos no están saliendo» (decisión del cliente, 2026-12-08): el admin y los Aprobadores."""
    return is_approver(a)


def can_view_contractors(a: Actor) -> bool:
    """Menú «Contratistas»: aprobadores, gestores y revisores de contratistas. Gerencia no, salvo con una marca
    (decisión del cliente, 2026-12-07)."""
    return a.active and (is_approver(a) or a.contractor_manager or a.contractor_reviewer)


def can_edit_contractors(a: Actor) -> bool:
    """Alta, ficha, activar/desactivar, importar, contratos, responder y subir documentos: aprobadores y gestores."""
    return a.active and (is_approver(a) or a.contractor_manager)


def can_review_topic(a: Actor, topic: Topic) -> bool:
    """Aceptar o rechazar lo de un tema: un aprobador (cualquier tema, respaldo si falta un revisor) o un revisor
    asignado a ese tema. Que no revise lo que subió él mismo lo decide quien conoce el envío."""
    if not a.active:
        return False
    return is_approver(a) or (a.contractor_reviewer and topic in a.reviewer_topics)


def can_review_any_topic(a: Actor) -> bool:
    """Bandeja «Por revisar»."""
    return any(can_review_topic(a, t) for t in Topic)


def can_review_submission(a: Actor, topic: Topic, *, actor_took_part: bool) -> bool:
    """Aceptar o rechazar un envío del cuestionario: quien revisa su tema, y nunca quien lo envió o subió alguno de
    sus archivos (tampoco un aprobador)."""
    return not actor_took_part and can_review_topic(a, topic)


def can_reopen_requirement(a: Actor, *, actor_took_part: bool) -> bool:
    """Reabrir un requisito aceptado (etapa 2, 2026-12-08): el Aprobador (coordinador de planta o admin), con motivo;
    nunca quien envió o subió ese documento (como revisar)."""
    return not actor_took_part and is_approver(a)


def can_withdraw_requirement(a: Actor, *, actor_is_author: bool) -> bool:
    """Quitar lo que se subió por error (fase 11, §11.5): un archivo de un envío por revisar (lo quita quien lo subió)
    o una respuesta por revisar sin archivo (quien la envió), o un aprobador. Siempre alguien que gestiona
    contratistas: un revisor no quita nada. Que siga por revisar lo decide quien conoce el envío."""
    return can_edit_contractors(a) and (actor_is_author or is_approver(a))


def can_download_requirement_file(a: Actor, topic: Topic) -> bool:
    """Ver o descargar un documento del cuestionario: quien lo gestiona (aprobadores y gestores) o lo revisa."""
    return can_edit_contractors(a) or can_review_topic(a, topic)


def can_view_contracts(a: Actor) -> bool:
    """El contrato de un contratista: aprobadores, gestores y revisores del tema Legal."""
    return can_edit_contractors(a) or can_review_topic(a, Topic.LEGAL)


def can_export_contractors(a: Actor) -> bool:
    """Excel de contratistas para auditoría (2026-12-08, §11.11): Aprobador, gestores y revisores de Legal (quienes ven
    contratos)."""
    return can_view_contracts(a)


def can_download_dossier(a: Actor) -> bool:
    """Expediente ZIP de un contratista (2026-12-08, §11.11): quien ve algún documento (de un tema o el contrato). El
    contenido se limita a lo que cada quien ya ve."""
    return can_view_contracts(a) or any(can_download_requirement_file(a, t) for t in Topic)


def can_manage_topic_reviewers(a: Actor) -> bool:
    """Pantalla «Revisores por tema»: los aprobadores."""
    return is_approver(a)


def can_set_contractor_flags(a: Actor, target: Actor) -> bool:
    """Dar o quitar las marcas de gestor y revisor de contratistas (en Usuarios): quien gestiona a esa persona (el
    admin a cualquiera, el Aprobador solo a usuarios sin rol global). Nunca a un aprobador: ya puede todo."""
    if target.global_role in (GlobalRole.ADMIN, GlobalRole.COORDINADOR_PLANTA):
        return False
    return can_manage_user(a, target)


def can_review_contractors_on_home(a: Actor) -> bool:
    """Tarjeta y panel «Por revisar» de contratistas en el inicio (fase 11) y aviso diario `contratistas_por_revisar`
    (§11.8): coordinador de planta activo, o revisor activo con la marca y algún tema asignado. Un tema sin la marca de
    revisor no cuenta (la bandeja tampoco le deja revisar). El admin no (no recibe avisos, §2.1)."""
    if not a.active or a.global_role == GlobalRole.ADMIN:
        return False
    return is_plant_coordinator(a) or (a.contractor_reviewer and bool(a.reviewer_topics))


def can_be_topic_reviewer(candidate: Actor) -> bool:
    """Elegible en «Revisores por tema»: activo con la marca de revisor, o coordinador de planta. El admin nunca (no
    recibe avisos)."""
    if not candidate.active or candidate.global_role == GlobalRole.ADMIN:
        return False
    return candidate.contractor_reviewer or is_plant_coordinator(candidate)

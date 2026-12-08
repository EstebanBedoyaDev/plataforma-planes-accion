from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.domain import permissions as p
from app.domain.permissions import DeptRole, GlobalRole
from app.models import User
from app.routers.auth import DepartmentRoleOut
from app.services import invitations
from app.services import users as service
from app.services.actors import actor_of
from app.validation_errors import ReglaInvalida

router = APIRouter(prefix="/api/v1/users", tags=["usuarios"])


class UserOut(BaseModel):
    id: int
    nombre: str
    email: str | None
    rol_global: str
    activo: bool
    invitacion_pendiente: bool  # aún no ha creado su contraseña
    departamentos: list[DepartmentRoleOut]
    gestionable: bool  # quien consulta puede editarlo (`can_manage_user`); la UI oculta si no
    desactivable: bool  # además no es él mismo (`can_deactivate_user`); el resto lo decide el servicio
    contrasena_restablecible: bool  # `can_reset_password`, activo y con contraseña (si no, «Reemitir invitación»)
    # Módulo de contratistas (reglas-negocio §11): marcas y si quien consulta puede cambiarlas
    gestor_contratistas: bool
    revisor_contratistas: bool
    permisos_contratistas_editables: bool

    @classmethod
    def of(cls, user: User, viewer: User) -> "UserOut":
        return cls(
            id=user.id,
            nombre=user.full_name,
            email=user.email,
            rol_global=user.global_role,
            activo=user.active,
            invitacion_pendiente=user.password_hash is None,
            departamentos=[
                DepartmentRoleOut(id=m.department.id, codigo=m.department.code, nombre=m.department.name, rol=m.role)
                for m in sorted(user.memberships, key=lambda m: m.department.code)
            ],
            gestionable=p.can_manage_user(actor_of(viewer), actor_of(user)),
            desactivable=p.can_deactivate_user(actor_of(viewer), actor_of(user), is_self=viewer.id == user.id),
            contrasena_restablecible=user.active
            and user.password_hash is not None
            and p.can_reset_password(actor_of(viewer), actor_of(user), is_self=viewer.id == user.id),
            gestor_contratistas=bool(user.contractor_manager),
            revisor_contratistas=bool(user.contractor_reviewer),
            permisos_contratistas_editables=p.can_set_contractor_flags(actor_of(viewer), actor_of(user)),
        )


class InvitationOut(BaseModel):
    enlace_invitacion: str  # se muestra una sola vez; en BD solo queda el hash del token
    vence: datetime

    @classmethod
    def of(cls, token: str, expires_at: datetime) -> "InvitationOut":
        return cls(enlace_invitacion=invitations.link(token), vence=expires_at.replace(tzinfo=UTC))


class UserCreatedOut(InvitationOut):
    usuario: UserOut


class MembershipIn(BaseModel):
    departamento_id: int
    rol: DeptRole


def _as_mapping(items: list[MembershipIn]) -> dict[int, DeptRole]:
    return {m.departamento_id: m.rol for m in items}


def _no_repeated_departments(items: list[MembershipIn]) -> list[MembershipIn]:
    if len({m.departamento_id for m in items}) != len(items):
        raise ReglaInvalida("Un departamento aparece más de una vez")
    return items


class UserIn(BaseModel):
    email: str = Field(min_length=3, max_length=190)
    nombre: str = Field(min_length=1, max_length=160)
    rol_global: GlobalRole = GlobalRole.USUARIO
    departamentos: list[MembershipIn] = []

    _check_departments = field_validator("departamentos")(_no_repeated_departments)


class UserPatch(BaseModel):
    email: str | None = Field(None, min_length=3, max_length=190)
    nombre: str | None = Field(None, min_length=1, max_length=160)
    rol_global: GlobalRole | None = None


class MembershipsIn(BaseModel):
    departamentos: list[MembershipIn]

    _check_departments = field_validator("departamentos")(_no_repeated_departments)


@router.get("")
def list_users(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[UserOut]:
    return [UserOut.of(u, user) for u in service.list_users(db, user)]


@router.get("/{user_id}")
def get_user(user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> UserOut:
    return UserOut.of(service.get_user(db, user, user_id), user)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(body: UserIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> UserCreatedOut:
    created, token, expires_at = service.create_user(
        db,
        user,
        email=body.email,
        full_name=body.nombre,
        global_role=body.rol_global,
        memberships=_as_mapping(body.departamentos),
    )
    invitation = InvitationOut.of(token, expires_at)
    return UserCreatedOut(usuario=UserOut.of(created, user), **invitation.model_dump())


@router.patch("/{user_id}")
def update_user(
    user_id: int, body: UserPatch, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> UserOut:
    target = service.get_user(db, user, user_id)
    updated = service.update_user(
        db, user, target, full_name=body.nombre, email=body.email, global_role=body.rol_global
    )
    return UserOut.of(updated, user)


@router.put("/{user_id}/departamentos")
def set_departments(
    user_id: int, body: MembershipsIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> UserOut:
    target = service.get_user(db, user, user_id)
    return UserOut.of(service.set_memberships(db, user, target, _as_mapping(body.departamentos)), user)


class ContractorFlagsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gestor_contratistas: bool
    revisor_contratistas: bool


@router.put("/{user_id}/permisos-contratistas")
def set_contractor_flags(
    user_id: int, body: ContractorFlagsIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> UserOut:
    """Marcas de gestor y revisor de contratistas; cambiarlas cierra las sesiones de la persona."""
    target = service.get_user(db, user, user_id)
    updated = service.set_contractor_flags(
        db, user, target, manager=body.gestor_contratistas, reviewer=body.revisor_contratistas
    )
    return UserOut.of(updated, user)


@router.post("/{user_id}/desactivar")
def deactivate(user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> UserOut:
    return UserOut.of(service.deactivate(db, user, service.get_user(db, user, user_id)), user)


@router.post("/{user_id}/reactivar")
def reactivate(user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> UserOut:
    return UserOut.of(service.reactivate(db, user, service.get_user(db, user, user_id)), user)


class ResetPasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comentario: str = Field(max_length=500)

    @field_validator("comentario")
    @classmethod
    def _required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ReglaInvalida("Indica el motivo del restablecimiento")
        return v


@router.post("/{user_id}/restablecer-contrasena")
def reset_password(
    user_id: int, body: ResetPasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> InvitationOut:
    """Borra la contraseña, cierra sus sesiones y devuelve un enlace de invitación nuevo (se muestra una vez)."""
    token, expires_at = service.reset_password(db, user, service.get_user(db, user, user_id), body.comentario)
    return InvitationOut.of(token, expires_at)


@router.post("/{user_id}/invitacion")
def reissue_invitation(
    user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> InvitationOut:
    token, expires_at = service.reissue_invitation(db, user, service.get_user(db, user, user_id))
    return InvitationOut.of(token, expires_at)

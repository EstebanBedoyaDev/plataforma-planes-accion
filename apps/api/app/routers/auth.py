from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.client_ip import resolve_client_ip
from app.config import evidences_enabled, get_settings
from app.db import get_db
from app.deps import SESSION_INVALID, current_user, optional_session
from app.domain import permissions as p
from app.domain.contractors import Topic
from app.domain.departments import DepartmentKind
from app.domain.permissions import DeptRole, GlobalRole
from app.models import User, UserSession
from app.security import clear_session_cookie, create_token, set_session_cookie
from app.services import auth as auth_service
from app.services import dashboards as dashboards_service
from app.services.actors import actor_of
from app.services.sessions import revoke_session

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

INVALID_CREDENTIALS = "Correo o contraseña incorrectos"
TOO_MANY_ATTEMPTS = "Demasiados intentos fallidos. Intenta de nuevo más tarde."


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=1024)  # tope: argon2 sobre textos enormes es un DoS


class DepartmentRoleOut(BaseModel):
    id: int
    codigo: str
    nombre: str
    rol: str


class PermisosOut(BaseModel):
    """Lo que la UI puede ofrecer, calculado con app/domain/permissions.py: el frontend no deduce permisos del rol
    (solo oculta lo que no aplica; el backend vuelve a decidir en cada petición)."""

    ver_planes: bool  # algún departamento cuyos planes puede ver (menú "Planes")
    gestionar_planes: bool  # crear y editar planes y acciones
    gestionar_departamentos: bool
    gestionar_usuarios: bool
    roles_globales_asignables: list[GlobalRole]
    roles_departamento_asignables: list[DeptRole]
    # Tableros que ofrece la web (reglas-negocio §4.1): ve algún departamento activo de ese tipo
    ver_tablero_areas: bool
    ver_tablero_infraestructura: bool
    # Contratistas (reglas-negocio §11)
    ver_contratistas: bool
    gestionar_contratistas: bool  # fichas, importar, contratos, responder y subir documentos
    temas_revision: list[str]  # temas que puede aceptar o rechazar (todos para un aprobador)
    ver_contratos: bool
    gestionar_revisores: bool  # pantalla «Revisores por tema»
    ver_estado_correos: bool  # alerta «Los correos no están saliendo» (admin y Aprobadores, 2026-12-08)
    exportar_contratistas: bool  # Excel y expediente para auditoría (2026-12-08)
    # «Por revisar» de contratistas en el inicio (fase 11): quien recibe el aviso `contratistas_por_revisar`
    revisa_contratistas_inicio: bool

    @classmethod
    def of(cls, user: User, db: Session) -> "PermisosOut":
        a = actor_of(user)
        globales, de_departamento = p.assignable_global_roles(a), p.assignable_dept_roles(a)
        kinds = dashboards_service.visible_kinds(db, user)
        return cls(
            ver_planes=p.can_view_any_department(a),
            gestionar_planes=p.can_manage_plans(a),
            gestionar_departamentos=p.can_manage_departments(a),
            gestionar_usuarios=p.can_manage_users(a),
            roles_globales_asignables=[r for r in GlobalRole if r in globales],  # orden de declaración
            roles_departamento_asignables=[r for r in DeptRole if r in de_departamento],
            ver_tablero_areas=DepartmentKind.AREAS in kinds,
            ver_tablero_infraestructura=DepartmentKind.INFRAESTRUCTURA in kinds,
            ver_contratistas=p.can_view_contractors(a),
            gestionar_contratistas=p.can_edit_contractors(a),
            temas_revision=[t.value for t in Topic if p.can_review_topic(a, t)],
            ver_contratos=p.can_view_contracts(a),
            gestionar_revisores=p.can_manage_topic_reviewers(a),
            ver_estado_correos=p.can_view_mail_health(a),
            exportar_contratistas=p.can_export_contractors(a),
            revisa_contratistas_inicio=p.can_review_contractors_on_home(a),
        )


class FuncionesOut(BaseModel):
    """Funciones encendidas en este despliegue (la UI solo oculta lo apagado)."""

    evidencias: bool  # EVIDENCIAS_HABILITADAS (decisión del cliente, 2026-11-28: apagadas por defecto)


class MeOut(BaseModel):
    id: int
    nombre: str
    email: str | None
    rol_global: str
    departamentos: list[DepartmentRoleOut]
    permisos: PermisosOut
    funciones: FuncionesOut

    @classmethod
    def of(cls, user: User, db: Session) -> "MeOut":
        return cls(
            id=user.id,
            nombre=user.full_name,
            email=user.email,
            rol_global=user.global_role,
            departamentos=[
                DepartmentRoleOut(id=m.department.id, codigo=m.department.code, nombre=m.department.name, rol=m.role)
                for m in sorted(user.memberships, key=lambda m: m.department.code)
            ],
            permisos=PermisosOut.of(user, db),
            funciones=FuncionesOut(evidencias=evidences_enabled()),
        )


def _client_ip(request: Request) -> str:
    """IP de la conexión, o la de X-Forwarded-For si la conexión viene de un proxy de TRUSTED_PROXIES."""
    peer = request.client.host if request.client else None
    return resolve_client_ip(peer, request.headers.get("x-forwarded-for"), get_settings().trusted_proxies)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> MeOut:
    try:
        user, session = auth_service.authenticate(db, body.email, body.password, _client_ip(request))
    except auth_service.TooManyAttempts as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY_ATTEMPTS) from e
    except auth_service.InvalidCredentials as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID_CREDENTIALS) from e
    set_session_cookie(response, create_token(user.id, session.id, session.expires_at))
    return MeOut.of(user, db)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response, session: UserSession | None = Depends(optional_session), db: Session = Depends(get_db)
) -> None:
    """Revoca solo la sesión de este dispositivo; las demás del usuario siguen activas."""
    if session is not None:
        revoke_session(db, session)
    clear_session_cookie(response)


class ChangePasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actual: str = Field(min_length=1, max_length=1024)
    nueva: str = Field(min_length=1, max_length=4096)  # el servicio da el mensaje de longitud (mín. 12, máx. 1024)


@router.post("/contrasena", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordIn,
    request: Request,
    user: User = Depends(current_user),
    session: UserSession | None = Depends(optional_session),
    db: Session = Depends(get_db),
) -> None:
    """«Cambiar mi contraseña»: pide la actual (mismo cerrojo y conteo que el login), conserva esta sesión y cierra
    las demás."""
    if session is None:  # no pasa (current_user ya exigió una sesión válida), pero nunca un 500
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_INVALID)
    try:
        auth_service.change_own_password(
            db,
            user_id=user.id,
            email=user.email,
            session_id=session.id,
            current=body.actual,
            new=body.nueva,
            ip=_client_ip(request),
        )
    except auth_service.TooManyAttempts as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY_ATTEMPTS) from e
    except auth_service.SessionGone as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_INVALID) from e


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> MeOut:
    return MeOut.of(user, db)

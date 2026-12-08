"""Modelo de datos (SQLAlchemy 2.0, MySQL 8).

Decisiones (docs/reglas-negocio.md):
- `actions.status` es el estado de flujo. La condición (vencida, por vencer…) NO se guarda.
- Hallazgo, acción y evidencia esperada son campos separados (en Excel se mezclaban).
- Norma/cláusula versionadas: RSPO P&C 2018 y 2024 numeran distinto.
- Campos de recurrencia presentes pero opcionales (fase 2), para no migrar después.
- `audit_log` desde el MVP: la trazabilidad es lo que pide el auditor.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.domain.condition import DEFAULT_WARN_DAYS, Status
from app.domain.contractor_questionnaire import Answer, Review
from app.domain.contractors import Category, RiskLevel, Scope, Topic
from app.domain.departments import DepartmentKind


class Base(DeclarativeBase):
    # Nombres de constraints deterministas: Alembic puede borrarlos/renombrarlos sin depender de MySQL.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class TimestampMixin:
    # UTC: app.db fija time_zone='+00:00' en cada conexión, así NOW() devuelve UTC.
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# ---------- Organización y usuarios ----------


class Department(TimestampMixin, Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)  # RH, SSO, CAL…
    name: Mapped[str] = mapped_column(String(120))
    site: Mapped[str | None] = mapped_column(String(120))  # planta / sede (multi-sede a futuro)
    # Días de aviso: umbral de "por vencer" de las acciones de sus planes (reglas-negocio §3). Sin default en la
    # base: el valor por defecto lo pone la aplicación (DEFAULT_WARN_DAYS).
    warn_days: Mapped[int] = mapped_column(Integer, default=DEFAULT_WARN_DAYS)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Tablero donde salen sus planes (reglas-negocio §4.1): áreas (RH, SSO…) o infraestructura. Lo cambia el admin.
    kind: Mapped[str] = mapped_column(
        Enum(*[k.value for k in DepartmentKind], name="department_kind"),
        default=DepartmentKind.AREAS.value,
        server_default=DepartmentKind.AREAS.value,
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(String(190), unique=True)
    # None = invitado que aún no crea su contraseña (ver UserInvitation) o usuario sin acceso
    password_hash: Mapped[str | None] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(160))
    # Un solo valor por usuario (nadie es a la vez admin y coordinador de planta). Ser responsable de acciones
    # no es un rol: ver app/domain/permissions.py.
    global_role: Mapped[str] = mapped_column(
        Enum("admin", "coordinador_planta", "gerencia", "usuario", name="global_role"), default="usuario"
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Módulo de contratistas (reglas-negocio §11): marcas que dan el admin o el Aprobador en Usuarios; cambiarlas
    # revoca las sesiones del usuario. Los temas del revisor están en `contractor_topic_reviewers`.
    contractor_manager: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    contractor_reviewer: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    memberships: Mapped[list[UserDepartment]] = relationship(back_populates="user")
    # selectin: en listas (Usuarios, candidatos) una sola consulta para todos, no una por usuario
    reviewer_topics: Mapped[list[ContractorTopicReviewer]] = relationship(viewonly=True, lazy="selectin")


class UserDepartment(Base):
    """Rol POR departamento: una persona puede ser jefa en SSO y responsable en Calidad.

    Ninguno aprueba: eso lo hace el coordinador de planta (`users.global_role`).
    """

    __tablename__ = "user_departments"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), primary_key=True)
    role: Mapped[str] = mapped_column(Enum("jefe", "responsable", "consulta", name="dept_role"))
    user: Mapped[User] = relationship(back_populates="memberships")
    department: Mapped[Department] = relationship()


class UserInvitation(Base):
    """Enlace personal de un solo uso para que un usuario nuevo cree su contraseña (vence en 72 h).

    Solo se guarda el hash (sha256) del token: el enlace se muestra una vez a quien crea al usuario.
    """

    __tablename__ = "user_invitations"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)  # UTC, lo fija el servicio con utcnow()
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)  # al emitir otra o desactivar al usuario
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class ResponsibleAlias(Base):
    """Nombres libres de los Excel ('Ana', 'Pedro ') -> usuario. Lo usa el importador (reglas-negocio §9).

    Únicos por departamento: el mismo nombre puede ser personas distintas en dos departamentos. Se escriben solo al
    confirmar una importación (con su audit_log).
    """

    __tablename__ = "responsible_aliases"
    __table_args__ = (UniqueConstraint("department_id", "alias_normalized"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    alias_normalized: Mapped[str] = mapped_column(String(160))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


# ---------- Normas y auditorías ----------


class Standard(Base):
    __tablename__ = "standards"
    __table_args__ = (UniqueConstraint("code", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40))  # "RSPO P&C", "ISO 9001", "AG 229-2014"
    version: Mapped[str] = mapped_column(String(20))  # "2018", "2024"


class Clause(Base):
    __tablename__ = "clauses"
    __table_args__ = (UniqueConstraint("standard_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    standard_id: Mapped[int] = mapped_column(ForeignKey("standards.id"))
    code: Mapped[str] = mapped_column(String(20))  # "6.2.2"
    title: Mapped[str | None] = mapped_column(String(255))
    is_critical: Mapped[bool] = mapped_column(Boolean, default=False)  # indicador (C) en RSPO


class Audit(TimestampMixin, Base):
    """Origen de los hallazgos: auditoría externa (inicial/ASA/recertificación), interna u otra fuente."""

    __tablename__ = "audits"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(
        Enum("inicial", "anual", "recertificacion", "interna", "inspeccion", "otra", name="audit_kind")
    )
    standard_id: Mapped[int | None] = mapped_column(ForeignKey("standards.id"))
    certifier: Mapped[str | None] = mapped_column(String(160))  # organismo certificador
    closing_meeting_date: Mapped[date | None] = mapped_column(Date)  # base para plazos de NC
    notes: Mapped[str | None] = mapped_column(Text)


# ---------- Planes y acciones ----------


class Plan(TimestampMixin, Base):
    """Equivale a un archivo 'CRONOGRAMA DE ACTIVIDADES' de un departamento."""

    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    audit_id: Mapped[int | None] = mapped_column(ForeignKey("audits.id"))
    title: Mapped[str] = mapped_column(String(255))
    start_date: Mapped[date] = mapped_column(Date)
    # Fecha de finalización (meta del conteo regresivo, fase 8). Obligatoria en planes nuevos; NULL solo en los
    # anteriores a la fase 8 (el conteo usa entonces la fecha límite más lejana de sus acciones abiertas).
    end_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Enum("borrador", "activo", "cerrado", name="plan_status"), default="activo")
    department: Mapped[Department] = relationship()  # solo ORM (sin cambio de esquema)
    actions: Mapped[list[Action]] = relationship(back_populates="plan", order_by="Action.seq")


class Action(TimestampMixin, Base):
    __tablename__ = "actions"
    __table_args__ = (
        UniqueConstraint("plan_id", "seq"),
        Index("ix_actions_due_status", "due_date", "status"),  # para el job diario de alertas
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    seq: Mapped[int] = mapped_column(Integer)  # el "#" del Excel

    finding: Mapped[str | None] = mapped_column(Text)  # hallazgo / no conformidad
    action_text: Mapped[str] = mapped_column(Text)  # qué se va a hacer
    expected_evidence: Mapped[str | None] = mapped_column(Text)  # qué demuestra que se hizo
    finding_type: Mapped[str | None] = mapped_column(
        Enum("nc_mayor", "nc_menor", "observacion", "nc_interna", "mejora", name="finding_type")
    )
    clause_id: Mapped[int | None] = mapped_column(ForeignKey("clauses.id"))

    responsible_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    priority: Mapped[str] = mapped_column(Enum("alta", "media", "baja", name="priority"), default="media")
    # Agrupadores opcionales (formato de Infraestructura, tableros): texto corto, sin espacios sobrantes.
    district: Mapped[str | None] = mapped_column(String(100))
    farm: Mapped[str | None] = mapped_column(String(100))
    category: Mapped[str | None] = mapped_column(String(100))
    area: Mapped[str | None] = mapped_column(String(100))  # fase 8b: filtro "Área" (Infraestructura: su "Responsable")
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    original_due_date: Mapped[date] = mapped_column(Date)  # para medir reprogramaciones

    status: Mapped[Status] = mapped_column(
        Enum(Status, values_callable=lambda e: [m.value for m in e], name="action_status"),
        default=Status.PENDIENTE,
    )
    progress_pct: Mapped[int | None] = mapped_column(Integer)
    submitted_at: Mapped[date | None] = mapped_column(Date)
    completed_at: Mapped[date | None] = mapped_column(Date)  # fecha de cumplimiento (la que cuenta para "a tiempo")
    # "Cómo se verificó" al marcarla cumplida (decisión del cliente, 2026-11-28). Opcional; se ve como las evidencias.
    completion_note: Mapped[str | None] = mapped_column(String(500))

    # Recurrencia (fase 2). RRULE iCal, p. ej. "FREQ=MONTHLY;BYMONTHDAY=5".
    recurrence_rule: Mapped[str | None] = mapped_column(String(255))
    parent_action_id: Mapped[int | None] = mapped_column(ForeignKey("actions.id"))

    plan: Mapped[Plan] = relationship(back_populates="actions")
    responsible: Mapped[User | None] = relationship(foreign_keys=[responsible_id])
    evidences: Mapped[list[Evidence]] = relationship(back_populates="action")


class Evidence(Base):
    __tablename__ = "evidences"
    id: Mapped[int] = mapped_column(primary_key=True)
    action_id: Mapped[int] = mapped_column(ForeignKey("actions.id"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)  # UUID, nunca el nombre original
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    review_status: Mapped[str] = mapped_column(
        Enum("pendiente", "aprobada", "rechazada", name="review_status"), default="pendiente"
    )
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_comment: Mapped[str | None] = mapped_column(Text)
    action: Mapped[Action] = relationship(back_populates="evidences")
    uploader: Mapped[User] = relationship(foreign_keys=[uploaded_by])  # solo ORM
    reviewer: Mapped[User | None] = relationship(foreign_keys=[reviewed_by])


class Comment(Base):
    """Observaciones / bitácora de la acción."""

    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    action_id: Mapped[int] = mapped_column(ForeignKey("actions.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ---------- Trazabilidad, alertas, importaciones ----------


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_entity", "entity", "entity_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(40))  # "action", "plan", "evidence"…
    entity_id: Mapped[int] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(40))  # create, update, transition, import, login…
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    diff: Mapped[dict | None] = mapped_column(JSON)  # {"campo": [antes, después]}


class LoginAttempt(Base):
    """Intentos de login por email+IP: base del bloqueo por intentos fallidos.

    Existe aparte de audit_log porque un email inexistente no tiene usuario (audit_log.entity_id es obligatorio).
    Guarda datos personales (email, IP): purga > 90 días pendiente (docs/reglas-negocio.md).
    """

    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("ix_login_attempts_email_ip_at", "email", "ip", "at"),
        Index("ix_login_attempts_ip_at", "ip", "at"),  # tope por IP sin importar el correo
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(190))  # normalizado (minúsculas, sin espacios)
    ip: Mapped[str] = mapped_column(String(45))  # cabe IPv6
    outcome: Mapped[str] = mapped_column(Enum("ok", "fallido", "bloqueado", name="login_outcome"))
    at: Mapped[datetime] = mapped_column(DateTime)  # UTC, lo fija el servicio con utcnow()


class LoginLock(Base):
    """Cerrojo de fila que serializa los intentos de login de una misma clave (IP, o IP+correo en redes de confianza).

    `authenticate` hace INSERT … ON DUPLICATE KEY UPDATE sobre la fila antes de contar: InnoDB la bloquea en
    exclusiva hasta el commit del intento, así dos peticiones simultáneas no cuentan los mismos fallos.
    `key` es un HMAC (SECRET_KEY) de la IP: la tabla no guarda la IP legible.
    """

    __tablename__ = "login_locks"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime)  # UTC, último intento


class UserSession(Base):
    """Sesión de login revocable: su id va en el JWT como `jti`. Sin IP ni user-agent (mínimo necesario).

    Purga de sesiones vencidas/revocadas pendiente (docs/reglas-negocio.md §8).
    """

    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # uuid4
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)  # UTC, lo fija el servicio con utcnow()
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    user: Mapped[User] = relationship()


class Notification(Base):
    """Un aviso a un destinatario (reglas-negocio §5): se ve en la campana y sale por correo una vez.

    Nace dentro de la transacción del cambio (eventos) o en el job (plazos y resúmenes). `dedupe_key` única impide
    duplicados aunque el job corra dos veces. `data` lleva solo ids, números y fechas: nunca textos de la acción,
    del hallazgo ni nombres (el correo y la campana los calculan al leer). El estado del correo y la lectura no se
    auditan (única excepción a la regla 4): su rastro es esta tabla.
    """

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_created", "user_id", "created_at"),  # campana: los míos, recientes primero
        Index("ix_notifications_email_status_user", "email_status", "user_id"),  # job: pendientes por persona
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    action_id: Mapped[int | None] = mapped_column(ForeignKey("actions.id"))
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # app.domain.alerts.NoticeKind
    for_date: Mapped[date | None] = mapped_column(Date)  # día de la planta (avisos del job); NULL en eventos
    data: Mapped[dict | None] = mapped_column(JSON)
    dedupe_key: Mapped[str] = mapped_column(String(190), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)  # UTC, lo fija el servicio con utcnow()
    email_status: Mapped[str] = mapped_column(
        Enum("pendiente", "enviando", "enviado", "fallido", "descartado", "sin_confirmar", name="email_status"),
        default="pendiente",
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(20))  # solo el código SMTP, nunca el texto
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC, al reclamarlo para enviar
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    email_ref: Mapped[str | None] = mapped_column(String(36))  # uuid del correo que lo agrupó (tope diario)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    user: Mapped[User] = relationship()
    action: Mapped[Action | None] = relationship()
    plan: Mapped[Plan | None] = relationship()


class AlertRun(Base):
    """Una ejecución del job de avisos con sus conteos. `generated_for` (único) marca el día de la planta cuyos
    avisos de plazos y resúmenes ya se generaron; se escribe en la misma transacción que esos avisos."""

    __tablename__ = "alert_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    generated_for: Mapped[date | None] = mapped_column(Date, unique=True)
    created: Mapped[int] = mapped_column(Integer, default=0)
    sent: Mapped[int] = mapped_column(Integer, default=0)  # correos
    failed: Mapped[int] = mapped_column(Integer, default=0)
    discarded: Mapped[int] = mapped_column(Integer, default=0)
    # Código SMTP si el envío se detuvo (autenticación, cuota diaria, remitente rechazado): alerta del admin y los
    # Aprobadores (reglas-negocio §5.4). Solo el código, nunca el texto del servidor.
    stopped_code: Mapped[str | None] = mapped_column(String(20))


class ActionSnapshot(Base):
    """Foto de una acción al cierre de un día de la planta (evolución del cumplimiento, reglas-negocio §4.2): lo que
    registra una persona (estado, avance y fechas), nunca la condición ni textos. La escribe solo el job."""

    __tablename__ = "action_snapshots"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    action_id: Mapped[int] = mapped_column(ForeignKey("actions.id"), primary_key=True, index=True)
    status: Mapped[Status] = mapped_column(
        Enum(Status, values_callable=lambda e: [m.value for m in e], name="snapshot_status")
    )
    progress_pct: Mapped[int | None] = mapped_column(Integer)
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)


class SnapshotRun(Base):
    """Un día de fotos ya tomado. `snapshot_for` (único) se escribe en la misma transacción que sus filas: si falla a
    medias, el día no queda marcado y la siguiente ejecución lo reintenta (patrón de `alert_runs`)."""

    __tablename__ = "snapshot_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    snapshot_for: Mapped[date] = mapped_column(Date, unique=True)
    actions: Mapped[int] = mapped_column(Integer, default=0)  # filas escritas
    # Día reconstruido desde audit_log en la primera ejecución (anterior a ayer). Un relleno de días que el cron se
    # saltó no lo marca: se toma igual, rebobinando audit_log.
    reconstructed: Mapped[bool] = mapped_column(Boolean, default=False)


class ImportBatch(Base):
    """Una importación de Excel: nace en `preview` y termina `confirmado` (con su plan) o `descartado` (§9).

    `report` guarda solo el resumen, las advertencias y el nº de fila de las omitidas: nunca las filas del Excel
    ni los nombres de responsables (pueden traer datos personales y una vista previa descartada no los conserva).
    """

    __tablename__ = "import_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"))
    profile: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(Enum("preview", "confirmado", "descartado", name="import_status"))
    report: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC, al confirmar o descartar
    # Archivo original (fase 5): se guarda al confirmar. NULL en vistas previas y en importaciones anteriores.
    storage_key: Mapped[str | None] = mapped_column(String(36), unique=True)  # UUID, nunca el nombre original
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    mime_type: Mapped[str | None] = mapped_column(String(120))


# ---------- Contratistas (reglas-negocio §11, fase 10) ----------

TOPIC_ENUM = Enum(*[t.value for t in Topic], name="contractor_topic")


class ContractorTopicReviewer(Base):
    """Revisores por tema: uno o varios usuarios por tema (los asigna un aprobador)."""

    __tablename__ = "contractor_topic_reviewers"
    topic: Mapped[str] = mapped_column(TOPIC_ENUM, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)


class Contractor(TimestampMixin, Base):
    """Contratista de servicios con su ficha (sección 0 del formato CUM-FOR-RSPO-01). Nada se borra: se desactiva.

    No guarda el DPI del representante ni listas de trabajadores (mínimo necesario): esos van como documentos.
    """

    __tablename__ = "contractors"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))  # empresa o nombre comercial
    name_key: Mapped[str] = mapped_column(String(160), unique=True)  # normalizado: no se repite una empresa
    contact_name: Mapped[str | None] = mapped_column(String(160))
    phone: Mapped[str | None] = mapped_column(String(60))
    email: Mapped[str | None] = mapped_column(String(190))
    farm: Mapped[str | None] = mapped_column(String(100))
    user_area: Mapped[str | None] = mapped_column(String(100))  # área usuaria en Agroaceite
    service: Mapped[str | None] = mapped_column(String(160))
    legal_name: Mapped[str | None] = mapped_column(String(200))  # razón social
    tax_id: Mapped[str | None] = mapped_column(String(30))  # NIT
    legal_representative: Mapped[str | None] = mapped_column(String(160))
    workers_assigned: Mapped[int | None] = mapped_column(Integer)  # decide la aplicabilidad de SSO (2026-12-07)
    workers_total: Mapped[int | None] = mapped_column(Integer)
    uses_subcontractors: Mapped[bool | None] = mapped_column(Boolean)
    subcontractors: Mapped[str | None] = mapped_column(String(500))
    activity_scope: Mapped[str | None] = mapped_column(Enum(*[s.value for s in Scope], name="contractor_scope"))
    risk_level: Mapped[str | None] = mapped_column(Enum(*[r.value for r in RiskLevel], name="contractor_risk"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Versión del cuestionario con la que nació: una versión nueva no cambia las evaluaciones hechas.
    template_code: Mapped[str] = mapped_column(String(30))
    template_version: Mapped[str] = mapped_column(String(10))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    categories: Mapped[list[ContractorCategory]] = relationship(cascade="all, delete-orphan")
    contracts: Mapped[list[ContractorContract]] = relationship(
        order_by="(ContractorContract.start_date.desc(), ContractorContract.id.desc())", viewonly=True
    )


class ContractorCategory(Base):
    __tablename__ = "contractor_categories"
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractors.id"), primary_key=True)
    category: Mapped[str] = mapped_column(
        Enum(*[c.value for c in Category], name="contractor_category"), primary_key=True
    )


class ContractorContract(Base):
    """Contrato (PDF) con número y vigencia. Lo sube la empresa; se guarda la historia (vigente = inicio más
    reciente). El archivo se trata como una evidencia (§2.4): UUID en disco, nunca el nombre en audit_log."""

    __tablename__ = "contractor_contracts"
    id: Mapped[int] = mapped_column(primary_key=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractors.id"), index=True)
    number: Mapped[str] = mapped_column(String(60))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    file_name: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(36), unique=True)
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime)  # UTC, lo fija el servicio con utcnow()
    uploader: Mapped[User] = relationship(foreign_keys=[uploaded_by])


class ContractorImportBatch(Base):
    """Importación de la lista de contratistas: `preview` → `confirmado` o `descartado` (regla 5). `report` guarda
    solo conteos, advertencias y nº y motivo de las filas omitidas: nunca datos de las filas. No se guarda el archivo
    (trae datos personales de contacto)."""

    __tablename__ = "contractor_import_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(Enum("preview", "confirmado", "descartado", name="contractor_import_status"))
    report: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC


class ContractorSubmission(Base):
    """Un envío del cuestionario (reglas-negocio §11.5): una respuesta a un requisito. Nada se borra: el estado del
    requisito es el de su último envío; uno nuevo deja el anterior por revisar como `reemplazada`. `note` es la
    explicación de un N/A o la observación de un «Sí» (obligatoria sin archivo)."""

    __tablename__ = "contractor_submissions"
    __table_args__ = (Index("ix_contractor_submissions_req", "contractor_id", "requirement_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractors.id"))
    requirement_key: Mapped[str] = mapped_column(String(60))
    answer: Mapped[str] = mapped_column(Enum(*[a.value for a in Answer], name="contractor_answer"))
    commitment_date: Mapped[date | None] = mapped_column(Date)  # solo con «No»
    note: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(
        Enum(*[r.value for r in Review], name="contractor_submission_status"), index=True
    )
    submitted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC
    review_comment: Mapped[str | None] = mapped_column(String(500))  # motivo del rechazo
    # «Vence el» de un «Sí» (etapa 2, 2026-12-08): aceptado y vencido cuenta como «falta» (calculado, nunca guardado)
    expires_on: Mapped[date | None] = mapped_column(Date)
    # Reabrir un aceptado (Aprobador, con motivo): el motivo queda solo aquí, nunca en audit_log
    reopened_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC
    reopen_reason: Mapped[str | None] = mapped_column(String(500))
    contractor: Mapped[Contractor] = relationship()
    files: Mapped[list[ContractorFile]] = relationship(order_by="ContractorFile.id", viewonly=True)
    submitter: Mapped[User] = relationship(foreign_keys=[submitted_by])
    reviewer: Mapped[User | None] = relationship(foreign_keys=[reviewed_by])
    reopener: Mapped[User | None] = relationship(foreign_keys=[reopened_by])


class ContractorFile(Base):
    """Archivo de un envío «Sí». Como una evidencia (§2.4): UUID en disco, tipo por contenido, nunca el nombre en
    audit_log ni en logs."""

    __tablename__ = "contractor_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("contractor_submissions.id"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(36), unique=True)
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime)  # UTC


class ContractorSettings(Base):
    """Configuración del módulo de contratistas, una sola fila (id = 1): el plan de compromisos y su responsable
    (2026-12-08, §11.10). Lo fija el Aprobador en «Revisores por tema»."""

    __tablename__ = "contractor_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    commitments_plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"))
    commitments_responsible_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    plan: Mapped[Plan | None] = relationship()
    responsible: Mapped[User | None] = relationship()


class ContractorCommitment(Base):
    """Vínculo de un «No» aceptado con la acción de su compromiso (§11.10). El vigente de un requisito es el último por
    id; una acción cerrada queda como historia y un «No» posterior crea otra."""

    __tablename__ = "contractor_commitments"
    __table_args__ = (Index("ix_contractor_commitments_req", "contractor_id", "requirement_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractors.id"))
    requirement_key: Mapped[str] = mapped_column(String(60))
    action_id: Mapped[int] = mapped_column(ForeignKey("actions.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    action: Mapped[Action] = relationship()

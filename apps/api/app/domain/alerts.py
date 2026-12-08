"""Avisos (docs/reglas-negocio.md §5): qué aviso de plazo corresponde a una acción, claves de deduplicación y quién
puede recibir avisos. Puro (sin BD ni reloj): `today` siempre se inyecta.

Plazos (al responsable, acciones `pendiente`/`en_progreso` de planes activos): se envía solo el aviso MÁS URGENTE
que aplica hoy; los anteriores que no salieron (el job no corrió, o la acción nació dentro de la ventana) no se
envían después. Orden: vencida > vence hoy > faltan 1–3 días > por vencer (días de aviso del departamento).
"Vencida" sale una vez por fecha límite y luego un recordatorio por semana ISO (normalmente el lunes) mientras siga
vencida, nunca en la misma semana del primer aviso. La clave incluye la fecha límite: al reprogramar, los avisos
vuelven a aplicar con la fecha nueva.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from .condition import Status
from .plans import PlanStatus


class NoticeKind(StrEnum):
    # Eventos (en la transacción del cambio)
    ASIGNADA = "asignada"
    ASIGNADAS_PLAN = "asignadas_plan"  # plan que pasa a activo: un aviso por responsable con sus acciones
    FECHA_CAMBIADA = "fecha_cambiada"
    FECHAS_CAMBIADAS = "fechas_cambiadas"  # reprogramar en bloque: un aviso por responsable con sus acciones
    POR_REVISAR = "por_revisar"
    RECHAZADA = "rechazada"
    APROBADA = "aprobada"
    # Plazos (job diario)
    POR_VENCER = "por_vencer"
    FALTAN_3 = "faltan_3"
    VENCE_HOY = "vence_hoy"
    VENCIDA = "vencida"
    VENCIDA_RECORDATORIO = "vencida_recordatorio"
    # Resúmenes semanales (job, primera generación de la semana ISO)
    RESUMEN_DEPARTAMENTO = "resumen_departamento"
    RESUMEN_PLANTA = "resumen_planta"
    # Contratistas (reglas-negocio §11.8): solo conteos y enlaces, nunca nombres ni textos
    CONTRATISTAS_POR_REVISAR = "contratistas_por_revisar"  # job, una vez por día de la planta, a cada revisor
    CONTRATISTA_RECHAZADO = "contratista_rechazado"  # evento, a los gestores
    # Vencimientos (etapa 2, 2026-12-08): job, a los gestores, uno por contrato o documento y fecha
    CONTRATO_POR_VENCER = "contrato_por_vencer"  # contrato vigente: faltan 1–30 días para su fin
    CONTRATO_VENCE_HOY = "contrato_vence_hoy"  # contrato vigente: el día de su fin
    DOCUMENTO_POR_VENCER = "documento_por_vencer"  # documento aceptado con «Vence el»: faltan 0–30 días


DEADLINE_KINDS = frozenset(
    {
        NoticeKind.POR_VENCER,
        NoticeKind.FALTAN_3,
        NoticeKind.VENCE_HOY,
        NoticeKind.VENCIDA,
        NoticeKind.VENCIDA_RECORDATORIO,
    }
)
SUMMARY_KINDS = frozenset({NoticeKind.RESUMEN_DEPARTAMENTO, NoticeKind.RESUMEN_PLANTA})
# Avisos del flujo de evidencias: no se generan ni se envían con las evidencias apagadas (decisión del cliente,
# 2026-11-28; `EVIDENCIAS_HABILITADAS`).
REVIEW_KINDS = frozenset({NoticeKind.POR_REVISAR, NoticeKind.APROBADA, NoticeKind.RECHAZADA})
# Avisos que solo valen mientras el destinatario siga siendo el responsable de una acción abierta de un plan activo.
RESPONSIBLE_KINDS = DEADLINE_KINDS | {
    NoticeKind.ASIGNADA,
    NoticeKind.ASIGNADAS_PLAN,
    NoticeKind.FECHA_CAMBIADA,
    NoticeKind.FECHAS_CAMBIADAS,
}
# Avisos de un plan con varias acciones (`data.acciones`), sin `action_id`.
PLAN_KINDS = frozenset({NoticeKind.ASIGNADAS_PLAN, NoticeKind.FECHAS_CAMBIADAS})

EXPIRY_KINDS = frozenset(
    {NoticeKind.CONTRATO_POR_VENCER, NoticeKind.CONTRATO_VENCE_HOY, NoticeKind.DOCUMENTO_POR_VENCER}
)
CONTRACTOR_KINDS = frozenset({NoticeKind.CONTRATISTAS_POR_REVISAR, NoticeKind.CONTRATISTA_RECHAZADO}) | EXPIRY_KINDS
EXPIRY_WARNING_DAYS = 30  # contratos y documentos de contratistas (decisión del cliente, 2026-12-08)

# Aviso adicional antes del vencimiento: no cambia la condición (§3).
EXTRA_WARNING_DAYS = 3
ALERTABLE_STATUSES = frozenset({Status.PENDIENTE, Status.EN_PROGRESO})


@dataclass(frozen=True)
class DeadlineNotice:
    kind: NoticeKind
    period: str  # sufijo de la clave: "" o la semana ISO del recordatorio
    days_remaining: int  # negativo = días de atraso


def iso_week(d: date) -> str:
    year, week, _ = d.isocalendar()
    return f"{year}-W{week:02d}"


def _week_start(d: date) -> date:
    return d - timedelta(days=d.isoweekday() - 1)


def deadline_notice(
    *,
    today: date,
    due_date: date,
    warn_days: int,
    status: str,
    plan_status: str,
    has_responsible: bool,
    overdue_notified_on: date | None = None,
) -> DeadlineNotice | None:
    """El aviso de plazo que corresponde hoy, o None. `overdue_notified_on`: fecha (de la planta) del primer aviso
    de "vencida" de esta fecha límite al mismo destinatario, si ya existe."""
    if not has_responsible or plan_status != PlanStatus.ACTIVO or status not in ALERTABLE_STATUSES:
        return None
    days = (due_date - today).days
    if days < 0:
        if overdue_notified_on is None:
            return DeadlineNotice(NoticeKind.VENCIDA, "", days)
        if _week_start(today) > _week_start(overdue_notified_on):
            return DeadlineNotice(NoticeKind.VENCIDA_RECORDATORIO, iso_week(today), days)
        return None
    if days == 0:
        return DeadlineNotice(NoticeKind.VENCE_HOY, "", days)
    if days <= EXTRA_WARNING_DAYS:
        return DeadlineNotice(NoticeKind.FALTAN_3, "", days)
    if days <= warn_days:
        return DeadlineNotice(NoticeKind.POR_VENCER, "", days)
    return None


def summaries_due(today: date, *, previous_generation: date | None) -> bool:
    """Los resúmenes salen en la primera generación diaria de la semana ISO (normalmente el lunes; si el lunes no
    corrió el job, el siguiente día que corra)."""
    return previous_generation is None or _week_start(previous_generation) < _week_start(today)


# ---------- claves de deduplicación (únicas en notifications.dedupe_key, máx. 190) ----------


def deadline_dedupe_key(user_id: int, kind: NoticeKind, action_id: int, due_date: date, period: str) -> str:
    key = f"{kind}:u{user_id}:a{action_id}:{due_date.isoformat()}"
    return f"{key}:{period}" if period else key


def event_dedupe_key(user_id: int, kind: NoticeKind, ref_id: int, *, audit_id: int) -> str:
    """`audit_id`: la entrada de audit_log del cambio. Reasignar A→B→A vuelve a avisar a A."""
    return f"{kind}:u{user_id}:r{ref_id}:l{audit_id}"


def summary_dedupe_key(user_id: int, kind: NoticeKind, week: str, *, department_id: int | None = None) -> str:
    dept = f":d{department_id}" if department_id is not None else ""
    return f"{kind}:u{user_id}{dept}:{week}"


def contractor_reviews_dedupe_key(user_id: int, today: date) -> str:
    """Uno por revisor y día de la planta."""
    return f"{NoticeKind.CONTRATISTAS_POR_REVISAR}:u{user_id}:{today.isoformat()}"


def contract_notice(end_date: date, today: date) -> NoticeKind | None:
    """Contrato vigente: el día de su fin, «vence hoy»; 1–30 días antes, «por vencer» (si el job no corrió justo 30
    días antes, sale el primer día que corra dentro de la ventana). Uno de cada tipo por contrato y fecha de fin."""
    days = (end_date - today).days
    if days == 0:
        return NoticeKind.CONTRATO_VENCE_HOY
    if 0 < days <= EXPIRY_WARNING_DAYS:
        return NoticeKind.CONTRATO_POR_VENCER
    return None


def document_notice(expires_on: date | None, today: date) -> NoticeKind | None:
    """Documento aceptado con «Vence el»: 0–30 días antes. Uno por envío y fecha de vencimiento."""
    if expires_on is None:
        return None
    return NoticeKind.DOCUMENTO_POR_VENCER if 0 <= (expires_on - today).days <= EXPIRY_WARNING_DAYS else None


def expiry_dedupe_key(user_id: int, kind: NoticeKind, ref_id: int, on: date) -> str:
    """Clave con el contrato (o envío) y su fecha: si la fecha cambia, el aviso vuelve a aplicar."""
    return f"{kind}:u{user_id}:r{ref_id}:{on.isoformat()}"


def can_receive(*, active: bool, email: str | None, accepted: bool) -> bool:
    """Nunca a usuarios inactivos, sin correo o con la invitación sin aceptar."""
    return active and bool(email) and accepted

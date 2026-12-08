"""Job de avisos (docs/reglas-negocio.md §5.4): genera los avisos de plazos, los de documentos de contratistas por
revisar (§11.8) y los resúmenes semanales una vez por día de la planta y envía por correo los pendientes, agrupados
en un correo por persona.

- `today` (día de la planta) y `now` (UTC) llegan inyectados: nunca `date.today()` aquí.
- Generación: avisos y marcador `alert_runs.generated_for` en UNA transacción. Si falla a medias, no queda marcado
  y la siguiente ejecución la reintenta. `notifications.dedupe_key` (única) impide duplicados aunque dos
  ejecuciones coincidan: la segunda choca al confirmar y no escribe nada.
- Envío: se reclaman los avisos (`enviando` + commit) antes de enviar y se marcan `enviado` después. Un `enviando`
  que quedó de un proceso caído pasa a `sin_confirmar` y no se reenvía (sigue en la campana). Antes de enviar se
  vuelve a comprobar cada aviso (§5.2); el que ya no aplica queda `descartado`.
- Errores: temporal → se reintenta hasta `ALERTS_MAX_ATTEMPTS`; permanente → `fallido`; autenticación o cuota
  diaria agotada → se detiene el envío y todo queda pendiente. Solo se guarda el código.
- Logs: solo ids y conteos (nunca direcciones, nombres ni textos). audit_log: una entrada por ejecución con conteos,
  solo si hizo algo (§5.6).
"""

import logging
import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager, joinedload, selectinload

from app.config import Settings, evidences_enabled, utcnow
from app.domain import permissions as p
from app.domain.alerts import (
    ALERTABLE_STATUSES,
    DEADLINE_KINDS,
    EXPIRY_KINDS,
    EXTRA_WARNING_DAYS,
    PLAN_KINDS,
    RESPONSIBLE_KINDS,
    REVIEW_KINDS,
    NoticeKind,
    contractor_reviews_dedupe_key,
    deadline_dedupe_key,
    deadline_notice,
    iso_week,
    summaries_due,
    summary_dedupe_key,
)
from app.domain.condition import Compliance, Condition, Status
from app.domain.departments import INDICATOR_KINDS
from app.domain.plans import OPEN_ACTION_STATUSES, PlanStatus
from app.mail_templates import (
    ActionLine,
    ContractorLine,
    DepartmentSummary,
    Digest,
    ListedAction,
    PlantSummary,
    SummaryRow,
    render_digest,
)
from app.mailer import Outcome, SendFailure
from app.models import (
    Action,
    AlertRun,
    ContractorTopicReviewer,
    Department,
    Evidence,
    Notification,
    Plan,
    User,
    UserDepartment,
)
from app.services import audit, contractor_answers, contractor_expiries, indicators, notifications
from app.services import plans as plans_service
from app.services.actors import actor_of

log = logging.getLogger("app.alerts")
PLANT_TOTAL = "Total de planta"


class Sender:  # protocolo mínimo (mailer.SmtpSender)
    def send(self, msg) -> None: ...


@dataclass
class RunResult:
    generated: bool = False
    created: int = 0
    sent: int = 0  # correos
    failed: int = 0  # correos fallidos en esta ejecución
    discarded: int = 0  # avisos
    pending: int = 0  # avisos que siguen pendientes al terminar
    unconfirmed: int = 0  # `enviando` de un proceso caído → sin_confirmar
    cap_reached: bool = False
    stopped_code: str | None = None  # autenticación, cuota o remitente rechazado: el envío se detuvo
    server_unavailable: str | None = None  # conexión, TLS o 421: se detuvo y se reintenta en la siguiente
    run_id: int | None = None
    simulated: bool = False
    extra: dict = field(default_factory=dict)

    def did_something(self) -> bool:
        return bool(self.created) or self.sending_did_something()

    def sending_did_something(self) -> bool:
        return any(
            (self.sent, self.failed, self.discarded, self.unconfirmed, self.stopped_code, self.server_unavailable)
        )

    def counts(self) -> dict:
        return {
            "creados": self.created,
            "enviados": self.sent,
            "fallidos": self.failed,
            "descartados": self.discarded,
            "sin_confirmar": self.unconfirmed,
            "pendientes": self.pending,
            "tope_diario": self.cap_reached,
            "detenido_codigo": self.stopped_code,
            "servidor_no_disponible": self.server_unavailable,
        }

    def summary_line(self) -> str:
        line = (
            f"Avisos: creados {self.created}, enviados {self.sent} correo(s), fallidos {self.failed}, "
            f"descartados {self.discarded}, pendientes {self.pending}"
        )
        if self.unconfirmed:
            line += f", sin confirmar {self.unconfirmed}"
        if self.cap_reached:
            line += ". Tope diario de correos alcanzado: el resto sale mañana"
        if self.stopped_code:
            line += (
                f". Envío detenido por el servidor SMTP (código {self.stopped_code}): revisa la contraseña de "
                "aplicación o la cuota diaria"
            )
        if self.server_unavailable:
            line += (
                f". Servidor SMTP no disponible (código {self.server_unavailable}): se reintenta en la siguiente "
                "ejecución sin gastar intentos"
            )
        if self.simulated:
            line = "[simulación, nada se escribió ni se envió] " + line
        return line + "."


# ---------- generación ----------


def _open_actions_in_active_plans(db: Session, *where) -> list[Action]:
    return list(
        db.scalars(
            select(Action)
            .join(Plan, Plan.id == Action.plan_id)
            .join(Department, Department.id == Plan.department_id)
            .where(Plan.status == PlanStatus.ACTIVO, Action.status.in_(OPEN_ACTION_STATUSES), *where)
            .options(
                contains_eager(Action.plan).contains_eager(Plan.department),
                joinedload(Action.responsible).selectinload(User.memberships),
            )
            .order_by(Action.id)
        ).unique()
    )


def _deadline_notices(db: Session, today: date, existing: set[str]) -> int:
    max_warn = db.scalar(select(func.max(Department.warn_days))) or 0
    horizon = today + timedelta(days=max(max_warn, EXTRA_WARNING_DAYS))
    actions = _open_actions_in_active_plans(
        db,
        Action.status.in_(ALERTABLE_STATUSES),
        Action.responsible_id.is_not(None),
        Action.due_date <= horizon,
    )
    first_overdue: dict[str, date | None] = dict(
        db.execute(
            select(Notification.dedupe_key, Notification.for_date).where(
                Notification.kind == NoticeKind.VENCIDA, Notification.action_id.in_([a.id for a in actions])
            )
        ).all()
    )
    created = 0
    for a in actions:
        uid = a.responsible_id
        notice = deadline_notice(
            today=today,
            due_date=a.due_date,
            warn_days=a.plan.department.warn_days,
            status=a.status,
            plan_status=a.plan.status,
            has_responsible=True,
            overdue_notified_on=first_overdue.get(deadline_dedupe_key(uid, NoticeKind.VENCIDA, a.id, a.due_date, "")),
        )
        if notice is None:
            continue
        key = deadline_dedupe_key(uid, notice.kind, a.id, a.due_date, notice.period)
        if key in existing:
            continue
        n = notifications.add(
            db,
            recipient=a.responsible,
            kind=notice.kind,
            dedupe_key=key,
            action_id=a.id,
            plan_id=a.plan_id,
            for_date=today,
            data={"due_date": a.due_date.isoformat(), "dias": notice.days_remaining},
        )
        if n is not None:
            existing.add(key)
            created += 1
    return created


def _compliance_data(c: Compliance) -> dict:
    return {
        "cumplimiento": c.cumplimiento_a_la_fecha,
        "vencidas": c.vencidas,
        "por_vencer": c.por_vencer,
        "en_revision": c.en_revision,
    }


def _summaries(db: Session, today: date, existing: set[str]) -> int:
    week = iso_week(today)
    by_dept: dict[int, list[Action]] = defaultdict(list)
    for a in _open_actions_in_active_plans(db):
        if a.plan.department.kind in INDICATOR_KINDS:  # los compromisos de contratistas no van en resúmenes (§11.10)
            by_dept[a.plan.department_id].append(a)
    if not by_dept:
        return 0  # sin acciones abiertas en planes activos: nadie recibe resumen
    created = 0

    def _add(user: User, kind: NoticeKind, key: str, data: dict) -> None:
        nonlocal created
        if key in existing:
            return
        if notifications.add(db, recipient=user, kind=kind, dedupe_key=key, for_date=today, data=data):
            existing.add(key)
            created += 1

    # Jefes: uno por departamento (activo) con acciones abiertas. El admin nunca (como can_create_action).
    jefes = db.execute(
        select(User, UserDepartment.department_id)
        .join(UserDepartment, UserDepartment.user_id == User.id)
        .join(Department, Department.id == UserDepartment.department_id)
        .where(
            UserDepartment.role == p.DeptRole.JEFE,
            User.active.is_(True),
            User.global_role != p.GlobalRole.ADMIN,
            Department.active.is_(True),
            UserDepartment.department_id.in_(list(by_dept)),
        )
        .order_by(User.id, UserDepartment.department_id)
    ).all()
    timings = {a.id: indicators.timing(a, today).condicion for rows in by_dept.values() for a in rows}
    for user, dept_id in jefes:
        rows = by_dept[dept_id]
        # Cumplimiento con todas las acciones de los planes activos (también las completadas), como en Indicadores.
        compliance = {d.department.id: d.compliance for d in indicators.for_departments(db, user, today)[0]}
        data = {
            "department_id": dept_id,
            "cumplimiento": compliance[dept_id].cumplimiento_a_la_fecha,
            "vencidas": [a.id for a in rows if timings[a.id] == Condition.VENCIDA],
            "por_vencer": [a.id for a in rows if timings[a.id] == Condition.POR_VENCER],
            "en_revision": sum(1 for a in rows if timings[a.id] == Condition.EN_REVISION),
        }
        key = summary_dedupe_key(user.id, NoticeKind.RESUMEN_DEPARTAMENTO, week, department_id=dept_id)
        _add(user, NoticeKind.RESUMEN_DEPARTAMENTO, key, data)

    # Aprobadores y gerencia: un solo resumen consolidado de la planta (indicadores de planes activos).
    readers = list(
        db.scalars(
            select(User)
            .where(
                User.active.is_(True),
                # Nunca el admin, aunque actúe como aprobador (cuenta de soporte, 2026-12-05)
                User.global_role.in_([p.GlobalRole.COORDINADOR_PLANTA, p.GlobalRole.GERENCIA]),
            )
            .order_by(User.id)
        )
    )
    if readers:
        depts, total = indicators.for_departments(db, readers[0], today)
        data = {
            "filas": [{"department_id": d.department.id, **_compliance_data(d.compliance)} for d in depts],
            "total": _compliance_data(total) if total is not None else None,
        }
        for user in readers:
            _add(user, NoticeKind.RESUMEN_PLANTA, summary_dedupe_key(user.id, NoticeKind.RESUMEN_PLANTA, week), data)
    return created


def _contractor_reviews(db: Session, today: date) -> int:
    """Uno por día de la planta a cada revisor asignado a algún tema, y a cada coordinador de planta activo, con
    documentos por revisar (§11.8): los de sus temas y, para el coordinador, los de temas sin revisor.
    Nunca al admin."""
    existing = set(
        db.scalars(
            select(Notification.dedupe_key).where(
                Notification.kind == NoticeKind.CONTRATISTAS_POR_REVISAR, Notification.for_date == today
            )
        )
    )
    reviewers = db.scalars(
        select(User)
        .where(
            User.active.is_(True),
            User.global_role != p.GlobalRole.ADMIN,
            or_(
                User.id.in_(select(ContractorTopicReviewer.user_id)),
                User.global_role == p.GlobalRole.COORDINADOR_PLANTA,
            ),
        )
        .order_by(User.id)
    ).all()
    created = 0
    for user in reviewers:
        key = contractor_reviews_dedupe_key(user.id, today)
        if key in existing:
            continue
        count = contractor_answers.pending_count_for(db, user)
        if count and notifications.add(
            db,
            recipient=user,
            kind=NoticeKind.CONTRATISTAS_POR_REVISAR,
            dedupe_key=key,
            for_date=today,
            data={"documentos": count},
        ):
            created += 1
    return created


def generate(db: Session, *, today: date, now: datetime) -> tuple[int, AlertRun | None]:
    """Avisos de plazos y (si toca) resúmenes del día `today`, con el marcador, en una sola transacción.
    Devuelve (creados, fila de alert_runs) o (0, None) si el día ya estaba generado."""
    if db.scalar(select(AlertRun.id).where(AlertRun.generated_for == today)) is not None:
        return 0, None
    try:
        with db.no_autoflush:  # un choque de `dedupe_key` sale al confirmar, nunca en una consulta intermedia
            previous = db.scalar(select(func.max(AlertRun.generated_for)).where(AlertRun.generated_for < today))
            existing = set(
                db.scalars(
                    select(Notification.dedupe_key).where(Notification.kind.in_([k.value for k in DEADLINE_KINDS]))
                )
            )
            created = _deadline_notices(db, today, existing)
            created += _contractor_reviews(db, today)
            created += contractor_expiries.generate(db, today)
            if summaries_due(today, previous_generation=previous):
                week = iso_week(today)
                existing |= set(
                    db.scalars(select(Notification.dedupe_key).where(Notification.dedupe_key.like(f"resumen_%:{week}")))
                )
                created += _summaries(db, today, existing)
        run = AlertRun(started_at=now, generated_for=today, created=created, sent=0, failed=0, discarded=0)
        db.add(run)
        db.flush()
        if created:  # la generación queda auditada en su propia transacción (regla 4, §5.6)
            audit.record(
                db,
                entity="alert_run",
                entity_id=run.id,
                event="generate",
                user_id=None,
                diff={"dia": today.isoformat(), "creados": created},
            )
        db.commit()
    except IntegrityError:  # otra ejecución generó el mismo día a la vez: nada de esta queda escrito
        db.rollback()
        log.warning("generación del día omitida: otra ejecución la confirmó antes")
        return 0, None
    return created, run


# ---------- comprobación antes de enviar (§5.2) ----------


def _still_valid(db: Session, user: User, n: Notification) -> bool:
    if not notifications.recipient_ok(user):
        return False
    kind = NoticeKind(n.kind)
    if kind in REVIEW_KINDS and not evidences_enabled():
        return False  # pendiente de antes de apagar las evidencias: se descarta
    actor = actor_of(user)
    if kind == NoticeKind.RESUMEN_DEPARTAMENTO:
        dept = db.get(Department, (n.data or {}).get("department_id"))
        return (
            dept is not None
            and dept.active
            and user.global_role != p.GlobalRole.ADMIN
            and actor.memberships.get(dept.id) == p.DeptRole.JEFE
        )
    if kind == NoticeKind.RESUMEN_PLANTA:
        return user.global_role in (p.GlobalRole.COORDINADOR_PLANTA, p.GlobalRole.GERENCIA)
    if kind == NoticeKind.CONTRATISTAS_POR_REVISAR:
        return contractor_answers.pending_count_for(db, user) > 0  # se recalcula: si ya revisó todo, se descarta
    if kind == NoticeKind.CONTRATISTA_RECHAZADO:
        return p.can_edit_contractors(actor) and contractor_answers.rejection_still_open(db, n.data)
    if kind in EXPIRY_KINDS:
        return p.can_edit_contractors(actor) and contractor_expiries.still_valid(db, user, n)
    plan = n.plan
    if plan is None or not plans_service.can_view(user, plan):
        return False
    if kind in PLAN_KINDS:
        return plan.status == PlanStatus.ACTIVO and bool(_still_assigned(db, user, n))
    action = n.action
    if action is None:
        return False
    if kind in RESPONSIBLE_KINDS:
        if plan.status != PlanStatus.ACTIVO or action.responsible_id != user.id:
            return False
        if action.status in (Status.COMPLETADA, Status.CANCELADA):
            return False
        if kind in DEADLINE_KINDS:
            return action.status in ALERTABLE_STATUSES and action.due_date.isoformat() == (n.data or {}).get("due_date")
        return True
    if kind == NoticeKind.POR_REVISAR:
        evidences = db.scalars(select(Evidence).where(Evidence.action_id == action.id)).all()
        return (
            plan.status == PlanStatus.ACTIVO
            and action.status == Status.EN_REVISION
            and notifications.can_approve(user, action, evidences)
        )
    return True  # aprobada y rechazada: siempre, si el destinatario sigue siendo válido


def _still_assigned(db: Session, user: User, n: Notification) -> list[Action]:
    """Las acciones del aviso de plan que siguen a cargo del destinatario y abiertas; al reprogramar en bloque, además
    con la fecha del aviso (si se volvió a mover, ese aviso ya no la describe)."""
    data = n.data or {}
    where = [
        Action.id.in_(data.get("acciones") or []),
        Action.responsible_id == user.id,
        Action.status.in_(OPEN_ACTION_STATUSES),
    ]
    if NoticeKind(n.kind) == NoticeKind.FECHAS_CAMBIADAS:
        where.append(Action.due_date == _notice_due_date(n))
    return list(db.scalars(select(Action).where(*where).order_by(Action.seq)))


def _notice_due_date(n: Notification) -> date | None:
    value = (n.data or {}).get("due_date")
    return date.fromisoformat(value) if value else None


# ---------- armado del correo ----------


def _line(db: Session, user: User, n: Notification, today: date, base: str) -> ActionLine:
    kind = NoticeKind(n.kind)
    plan = n.plan
    common = {"kind": kind, "department": plan.department.name, "plan_title": plan.title}
    if kind in PLAN_KINDS:
        return ActionLine(
            **common,
            link=base + notifications.link(n),
            count=len(_still_assigned(db, user, n)),
            due_date=_notice_due_date(n) if kind == NoticeKind.FECHAS_CAMBIADAS else None,
        )
    a = n.action
    t = indicators.timing(a, today)
    return ActionLine(
        **common,
        link=base + notifications.link(n),
        seq=a.seq,
        due_date=a.due_date,
        condition=t.condicion,
        days=t.dias_restantes,
    )


def _listed(db: Session, ids: list[int], base: str) -> list[ListedAction]:
    if not ids:
        return []
    rows = db.scalars(
        select(Action)
        .where(Action.id.in_(ids))
        .options(joinedload(Action.plan), joinedload(Action.responsible))
        .order_by(Action.due_date, Action.plan_id, Action.seq)
    ).all()
    return [
        ListedAction(
            plan_title=a.plan.title,
            seq=a.seq,
            due_date=a.due_date,
            responsible=a.responsible.full_name if a.responsible else None,
            link=f"{base}/planes/{a.plan_id}?accion={a.id}",
        )
        for a in rows
    ]


def _summary_row(name: str, d: dict) -> SummaryRow:
    return SummaryRow(
        name, d.get("cumplimiento"), d.get("vencidas", 0), d.get("por_vencer", 0), d.get("en_revision", 0)
    )


def _digest(db: Session, user: User, rows: list[Notification], today: date, base: str) -> Digest:
    lines, depts, plant, contractors = [], [], None, []
    for n in rows:
        kind = NoticeKind(n.kind)
        data = n.data or {}
        if kind == NoticeKind.CONTRATISTAS_POR_REVISAR:
            count = contractor_answers.pending_count_for(db, user)  # el número de hoy, no el de la generación
            contractors.append(ContractorLine(kind=kind, link=base + notifications.link(n), count=count))
        elif kind == NoticeKind.CONTRATISTA_RECHAZADO:
            contractors.append(ContractorLine(kind=kind, link=base + notifications.link(n)))
        elif kind in EXPIRY_KINDS:
            on = contractor_expiries.notice_date(n)
            contractors.append(ContractorLine(kind=kind, link=base + notifications.link(n), on=on))
        elif kind == NoticeKind.RESUMEN_DEPARTAMENTO:
            dept = db.get(Department, data["department_id"])
            depts.append(
                DepartmentSummary(
                    department=dept.name,
                    cumplimiento=data.get("cumplimiento"),
                    vencidas=_listed(db, data.get("vencidas", []), base),
                    por_vencer=_listed(db, data.get("por_vencer", []), base),
                    en_revision=data.get("en_revision", 0),
                    link=f"{base}/indicadores",
                )
            )
        elif kind == NoticeKind.RESUMEN_PLANTA:
            names = dict(db.execute(select(Department.id, Department.name)).all())
            plant = PlantSummary(
                rows=[_summary_row(names.get(r["department_id"], "—"), r) for r in data.get("filas", [])],
                total=_summary_row(PLANT_TOTAL, data.get("total") or {}),
                link=f"{base}/indicadores",
            )
        else:
            lines.append(_line(db, user, n, today, base))
    return Digest(lines=lines, departments=depts, plant=plant, contractors=contractors)


# ---------- envío ----------


def _plant_day_bounds_utc(settings: Settings, now: datetime) -> tuple[datetime, datetime]:
    local_day = now.replace(tzinfo=UTC).astimezone(settings.tz).date()
    start = datetime.combine(local_day, time(0), tzinfo=settings.tz).astimezone(UTC).replace(tzinfo=None)
    end = datetime.combine(local_day + timedelta(days=1), time(0), tzinfo=settings.tz).astimezone(UTC)
    return start, end.replace(tzinfo=None)


def sent_today(db: Session, settings: Settings, now: datetime) -> int:
    start, end = _plant_day_bounds_utc(settings, now)
    return db.scalar(
        select(func.count(func.distinct(Notification.email_ref))).where(
            Notification.email_status == "enviado", Notification.sent_at >= start, Notification.sent_at < end
        )
    )


def _release_unconfirmed(db: Session) -> int:
    """`enviando` al empezar = proceso caído tras reclamar (el cerrojo impide otra ejecución): no se reenvía."""
    rows = db.scalars(select(Notification).where(Notification.email_status == "enviando")).all()
    for n in rows:
        n.email_status = "sin_confirmar"
        log.warning("aviso %s sin confirmar: el proceso anterior se detuvo durante el envío", n.id)
    db.commit()
    return len(rows)


def send_pending(
    db: Session,
    sender: Sender,
    settings: Settings,
    *,
    today: date,
    clock: Callable[[], datetime] = utcnow,
    result: RunResult,
) -> None:
    result.unconfirmed += _release_unconfirmed(db)
    pending_by_user: dict[int, list[int]] = defaultdict(list)
    for nid, uid in db.execute(
        select(Notification.id, Notification.user_id)
        .where(Notification.email_status == "pendiente")
        .order_by(Notification.user_id, Notification.created_at, Notification.id)
    ):
        pending_by_user[uid].append(nid)
    count_today = sent_today(db, settings, clock())
    base = settings.public_url

    for uid, ids in pending_by_user.items():
        if count_today >= settings.alerts_daily_cap:
            result.cap_reached = True
            log.warning("tope diario de correos alcanzado (%s)", settings.alerts_daily_cap)
            break
        user = db.scalar(select(User).where(User.id == uid).options(selectinload(User.memberships)))
        rows = list(
            db.scalars(
                select(Notification)
                .where(Notification.id.in_(ids))
                .options(
                    joinedload(Notification.plan).joinedload(Plan.department),
                    joinedload(Notification.action).joinedload(Action.plan).joinedload(Plan.department),
                )
                .order_by(Notification.created_at, Notification.id)
            ).unique()
        )
        keep = []
        for n in rows:
            if _still_valid(db, user, n):
                keep.append(n)
            else:
                n.email_status = "descartado"
                result.discarded += 1
                log.info("aviso %s descartado", n.id)
        if not keep:
            db.commit()
            continue
        msg = render_digest(_digest(db, user, keep, today, base), sender=settings.mail_from, to=user.email)
        ref = str(uuid.uuid4())
        for n in keep:  # reclamar antes de enviar
            n.email_status, n.claimed_at, n.email_ref = "enviando", clock(), ref
        db.commit()
        try:
            sender.send(msg)
        except SendFailure as f:
            if not _handle_failure(db, keep, f, settings, result):
                break
            continue
        now = clock()
        for n in keep:
            n.email_status, n.sent_at, n.last_error_code = "enviado", now, None
        db.commit()
        result.sent += 1
        count_today += 1
        log.info("correo enviado: usuario %s, avisos %s", uid, [n.id for n in keep])

    result.pending = db.scalar(select(func.count(Notification.id)).where(Notification.email_status == "pendiente"))


def _handle_failure(db: Session, rows: list[Notification], f: SendFailure, settings: Settings, result) -> bool:
    """Deja los avisos según el error. Devuelve False si hay que detener el envío de esta ejecución."""
    ids = [n.id for n in rows]
    if f.outcome in (Outcome.DETENER, Outcome.SERVIDOR):
        for n in rows:  # todo queda pendiente, sin gastar intentos
            n.email_status, n.claimed_at, n.email_ref, n.last_error_code = "pendiente", None, None, f.code
        db.commit()
        if f.outcome == Outcome.DETENER:
            result.stopped_code = f.code
        else:
            result.server_unavailable = f.code
        log.error("envío detenido (%s, código %s); avisos %s quedan pendientes", f.outcome, f.code, ids)
        return False
    for n in rows:
        n.attempts += 1
        n.last_error_code = f.code
        n.claimed_at, n.email_ref = None, None
        give_up = f.outcome == Outcome.PERMANENTE or n.attempts >= settings.alerts_max_attempts
        n.email_status = "fallido" if give_up else "pendiente"
    db.commit()
    result.failed += 1
    log.warning("correo fallido (%s, código %s): avisos %s", f.outcome, f.code, ids)
    return True


# ---------- ejecución completa ----------


def run(
    db: Session,
    sender: Sender,
    settings: Settings,
    *,
    today: date,
    now: datetime,
    generate_today: bool,
    simulate: bool = False,
    clock: Callable[[], datetime] = utcnow,
) -> RunResult:
    result = RunResult(simulated=simulate)
    if simulate:
        return _simulate(db, today=today, now=now, generate_today=generate_today, result=result)
    run_row = None
    if generate_today:
        result.created, run_row = generate(db, today=today, now=now)
        result.generated = run_row is not None
    try:
        send_pending(db, sender, settings, today=today, clock=clock, result=result)
    finally:  # aunque el envío falle de forma inesperada, lo que ya pasó queda auditado
        db.rollback()
        _record_sending(db, run_row, result, now=now, clock=clock)
    return result


def _record_sending(db: Session, run_row: AlertRun | None, result: RunResult, *, now, clock) -> None:
    """Entrada de la ejecución en audit_log solo si el envío hizo algo (la generación ya se auditó al confirmar)."""
    if result.sending_did_something():
        if run_row is None:
            run_row = AlertRun(started_at=now, created=0, sent=0, failed=0, discarded=0)
            db.add(run_row)
        run_row.finished_at = clock()
        run_row.sent, run_row.failed, run_row.discarded = result.sent, result.failed, result.discarded
        run_row.stopped_code = result.stopped_code
        db.flush()
        audit.record(db, entity="alert_run", entity_id=run_row.id, event="run", user_id=None, diff=result.counts())
        db.commit()
    if run_row is not None:
        result.run_id = run_row.id


def _simulate(db: Session, *, today: date, now: datetime, generate_today: bool, result: RunResult) -> RunResult:
    """Conteos sin escribir ni enviar: la generación se hace y se deshace (rollback); el envío solo se cuenta."""
    if generate_today and db.scalar(select(AlertRun.id).where(AlertRun.generated_for == today)) is None:
        previous = db.scalar(select(func.max(AlertRun.generated_for)).where(AlertRun.generated_for < today))
        existing = set(db.scalars(select(Notification.dedupe_key)))
        result.created = _deadline_notices(db, today, existing)
        result.created += _contractor_reviews(db, today)
        if summaries_due(today, previous_generation=previous):
            result.created += _summaries(db, today, existing)
        db.rollback()
    pending = db.execute(
        select(func.count(Notification.id), func.count(func.distinct(Notification.user_id))).where(
            Notification.email_status == "pendiente"
        )
    ).one()
    result.pending = pending[0] + result.created
    result.extra["destinatarios_pendientes"] = pending[1]
    return result

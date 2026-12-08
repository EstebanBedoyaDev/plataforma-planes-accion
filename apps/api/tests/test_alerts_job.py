"""Job de avisos (reglas-negocio §5.4): idempotencia, envío agrupado, tope diario, reintentos, descartes,
resúmenes, auditoría, privacidad y opciones del comando. SMTP falso (fixture autouse `smtp`)."""

import logging
import smtplib
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.cli import alerts as cli
from app.config import Settings
from app.domain.condition import Status
from app.mailer import SmtpSender
from app.models import Action, AlertRun, AuditLog, Notification
from app.services import actions as actions_svc
from app.services import alerts
from tests import factories as f

SUNDAY = date(2026, 10, 11)  # = factories.AS_OF
MONDAY = date(2026, 10, 12)
NOW = datetime(2026, 10, 11, 14, 0, tzinfo=UTC).replace(tzinfo=None)  # UTC naive (como utcnow) = 08:00 GT
SECRET = "TEXTO-DISTINTIVO-SALUD-7731"


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, secret_key="k" * 40, **kw)


class Clock:
    def __init__(self, start: datetime):
        self.now = start

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def org(db):
    # El sábado anterior (misma semana ISO) ya se generó: el domingo no es la primera generación de la semana y no
    # saca resúmenes. Los lunes sí.
    db.add(AlertRun(started_at=NOW, generated_for=SUNDAY - timedelta(days=1), created=0, sent=0, failed=0, discarded=0))
    db.commit()
    sso = f.dept(db, "SSO")
    rh = f.dept(db, "RH")
    return {
        "sso": sso,
        "rh": rh,
        "plan": f.plan(db, sso),
        "plan_rh": f.plan(db, rh),
        "coord": f.user(db, "coordinador_planta"),
        "coord2": f.user(db, "coordinador_planta"),
        "gerencia": f.user(db, "gerencia"),
        "jefe": f.user(db, memberships={sso: "jefe"}, name="Jefatura SSO"),
        "resp": f.user(db, memberships={sso: "responsable"}, name="Responsable Uno"),
        "resp2": f.user(db, memberships={sso: "responsable"}, name="Responsable Dos"),
        "resp_rh": f.user(db, memberships={rh: "responsable"}),
    }


def _action(db, org, who="resp", *, days: int, status=Status.PENDIENTE, plan="plan", today=SUNDAY) -> Action:
    a = f.action(db, org[plan].department, org[who], status, plan=org[plan])
    a.due_date = a.original_due_date = today + timedelta(days=days)
    db.commit()
    return a


def _run(db, *, today=SUNDAY, settings=None, clock=None, generate=True, simulate=False):
    settings = settings or _settings()
    clock = clock or Clock(NOW)
    with SmtpSender(settings) as sender:
        return alerts.run(
            db,
            sender,
            settings,
            today=today,
            now=clock(),
            generate_today=generate,
            simulate=simulate,
            clock=clock,
        )


def _notes(db, **where) -> list[Notification]:
    db.expire_all()
    q = select(Notification).order_by(Notification.id)
    for k, v in where.items():
        q = q.where(getattr(Notification, k) == v)
    return list(db.scalars(q))


def _bodies(smtp) -> list[str]:
    out = []
    for m in smtp.messages:
        out.append(m["Subject"])
        out += [part.get_content() for part in m.walk() if part.get_content_maintype() == "text"]
    return out


# ---------- generación e idempotencia ----------


def test_generates_deadline_notices_and_sends_one_email_per_person(db, org, smtp):
    _action(db, org, days=10)  # por vencer
    _action(db, org, days=0)  # vence hoy
    _action(db, org, "resp2", days=-3)  # vencida
    _action(db, org, "resp2", days=30)  # fuera de la ventana
    r = _run(db)
    assert (r.created, r.sent, r.failed, r.discarded, r.pending) == (3, 2, 0, 0, 0)
    assert {(n.user_id, n.kind) for n in _notes(db)} == {
        (org["resp"].id, "por_vencer"),
        (org["resp"].id, "vence_hoy"),
        (org["resp2"].id, "vencida"),
    }
    assert sorted(smtp.to()) == sorted([org["resp"].email, org["resp2"].email])
    assert all(n.email_status == "enviado" and n.for_date == SUNDAY for n in _notes(db))
    resp_mail = next(m for m in smtp.messages if m["To"] == org["resp"].email)
    assert resp_mail["Subject"] == "Agroaceite en Acción: 2 avisos nuevos"


def test_running_twice_gives_the_same_notices_and_emails(db, org, smtp):
    _action(db, org, days=5)
    _action(db, org, "resp2", days=-1)
    first = _run(db)
    notes = [(n.id, n.dedupe_key) for n in _notes(db)]
    second = _run(db)
    assert (first.created, first.sent) == (2, 2)
    assert (second.created, second.sent, second.generated) == (0, 0, False)
    assert [(n.id, n.dedupe_key) for n in _notes(db)] == notes
    assert len(smtp.messages) == 2


def test_day_marker_is_written_with_the_notices(db, org):
    _action(db, org, days=5)
    _run(db)
    run = db.scalar(select(AlertRun).where(AlertRun.generated_for == SUNDAY))
    assert run.created == 1


def test_failed_generation_leaves_no_marker_and_is_retried(db, org, monkeypatch):
    """Decisión A: avisos y marcador en una transacción; si falla a medias, nada queda y se reintenta."""
    _action(db, org, days=5)

    def boom(*a, **k):
        raise RuntimeError("fallo a mitad de la generación")

    with monkeypatch.context() as m, pytest.raises(RuntimeError):  # sin undo(): conserva el SMTP falso
        m.setattr(alerts, "_summaries", boom)
        _run(db, today=MONDAY)
    db.rollback()
    assert _notes(db) == [] and db.scalar(select(AlertRun.id).where(AlertRun.generated_for == MONDAY)) is None
    r = _run(db, today=MONDAY)
    assert r.generated and r.created >= 1
    assert db.scalar(select(AlertRun.id).where(AlertRun.generated_for == MONDAY)) is not None


def test_not_generated_before_the_hour_but_events_are_sent(db, org, smtp):
    _action(db, org, days=5)
    actions_svc.create(
        db,
        org["coord"],
        org["plan"].id,
        today=SUNDAY,
        action_text="x",
        due_date=SUNDAY + timedelta(days=60),
        responsible_id=org["resp2"].id,
    )
    r = _run(db, generate=False)
    assert (r.created, r.sent, r.generated) == (0, 1, False)
    assert [n.kind for n in _notes(db)] == ["asignada"]
    assert smtp.to() == [org["resp2"].email]


def test_skipped_days_send_only_the_most_urgent(db, org):
    a = _action(db, org, days=10)
    _run(db)  # por vencer
    # el job no corre los días +1 a +9
    _run(db, today=SUNDAY + timedelta(days=10))  # vence hoy
    assert [n.kind for n in _notes(db, action_id=a.id)] == ["por_vencer", "vence_hoy"]


def test_rescheduled_action_gets_notices_again(db, org):
    a = _action(db, org, days=2)
    _run(db)
    actions_svc.update(db, org["coord"], a.id, {"due_date": SUNDAY + timedelta(days=1)}, reason="Ajuste")
    _run(db, today=SUNDAY + timedelta(days=1))
    kinds = [(n.kind, (n.data or {}).get("due_date")) for n in _notes(db, action_id=a.id)]
    assert ("faltan_3", "2026-10-13") in kinds and ("vence_hoy", "2026-10-12") in kinds
    assert ("fecha_cambiada", None) in kinds


def test_overdue_weekly_reminder(db, org):
    a = _action(db, org, days=-2)  # vence el viernes 9
    _run(db)  # domingo: vencida
    _run(db, today=MONDAY)  # lunes: misma condición, otra semana ISO → recordatorio
    _run(db, today=MONDAY + timedelta(days=1))  # martes: nada
    assert [n.kind for n in _notes(db, action_id=a.id)] == ["vencida", "vencida_recordatorio"]


@pytest.mark.parametrize("status", [Status.EN_REVISION, Status.COMPLETADA, Status.CANCELADA])
def test_excluded_statuses(db, org, status):
    _action(db, org, days=0, status=status)
    assert _run(db).created == 0


def test_draft_and_closed_plans_and_no_responsible_excluded(db, org):
    for st in ("borrador", "cerrado"):
        plan = f.plan(db, org["sso"], status=st)
        a = f.action(db, org["sso"], org["resp"], plan=plan)
        a.due_date = SUNDAY
    f.action(db, org["sso"], None, plan=org["plan"]).due_date = SUNDAY
    db.commit()
    assert _run(db).created == 0


def test_department_warn_days_are_used(db, org):
    org["sso"].warn_days = 30
    db.commit()
    _action(db, org, days=25)
    assert [n.kind for n in _notes(db)] == [] and _run(db).created == 1


# ---------- envío: tope diario y errores ----------


def test_daily_cap_leaves_the_rest_for_tomorrow(db, org, smtp, caplog):
    _action(db, org, days=5)
    _action(db, org, "resp2", days=5)
    settings = _settings(alerts_daily_cap=1)
    r = _run(db, settings=settings)
    assert (r.sent, r.pending, r.cap_reached) == (1, 1, True)
    assert "Tope diario" in r.summary_line()
    again = _run(db, settings=settings)  # mismo día de la planta: nada más
    assert (again.sent, again.cap_reached) == (0, True)
    tomorrow = _run(db, settings=settings, today=MONDAY, clock=Clock(NOW + timedelta(days=1)))
    assert tomorrow.sent >= 1 and len(smtp.messages) >= 2


def test_temporary_failure_is_resent_once(db, org, smtp):
    _action(db, org, days=5)
    smtp.fail_next(smtplib.SMTPDataError(451, b"4.3.0 Try again later"))
    r1 = _run(db)
    (n,) = _notes(db)
    assert (r1.sent, r1.failed, n.email_status, n.attempts, n.last_error_code) == (0, 1, "pendiente", 1, "4.3.0")
    r2 = _run(db)
    r3 = _run(db)
    assert (r2.sent, r3.sent) == (1, 0)
    assert smtp.to() == [org["resp"].email]
    (n,) = _notes(db)
    assert n.email_status == "enviado" and n.last_error_code is None


def test_temporary_failures_stop_after_max_attempts(db, org, smtp):
    _action(db, org, days=5)
    settings = _settings(alerts_max_attempts=2)
    smtp.fail_next(smtplib.SMTPDataError(451, b"4.3.0 busy"), smtplib.SMTPDataError(452, b"4.3.1 busy"))
    _run(db, settings=settings)
    _run(db, settings=settings)
    _run(db, settings=settings)
    (n,) = _notes(db)
    assert (n.email_status, n.attempts, n.last_error_code) == ("fallido", 2, "4.3.1")
    assert smtp.messages == []


def test_permanent_failure_marks_failed(db, org, smtp):
    _action(db, org, days=5)
    smtp.fail_next(smtplib.SMTPRecipientsRefused({org["resp"].email: (550, b"5.1.1 no existe")}))
    _run(db)
    (n,) = _notes(db)
    assert (n.email_status, n.attempts, n.last_error_code) == ("fallido", 1, "5.1.1")


@pytest.mark.parametrize(
    "exc,code",
    [
        (smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted"), "5.7.8"),
        (smtplib.SMTPDataError(550, b"5.4.5 Daily user sending quota exceeded"), "5.4.5"),
    ],
)
def test_auth_or_quota_stops_sending_and_keeps_everything_pending(db, org, smtp, exc, code):
    _action(db, org, days=5)
    _action(db, org, "resp2", days=5)
    smtp.fail_next(exc)
    r = _run(db)
    assert (r.sent, r.failed, r.stopped_code, r.pending) == (0, 0, code, 2)
    assert all((n.email_status, n.attempts) == ("pendiente", 0) for n in _notes(db))
    assert code in r.summary_line()
    assert db.get(AlertRun, r.run_id).stopped_code == code  # alerta del admin y los Aprobadores (2026-12-08)
    r2 = _run(db)
    assert r2.sent == 2  # al resolverlo, sale todo
    assert db.get(AlertRun, r2.run_id).stopped_code is None


def test_crash_after_claim_is_not_resent(db, org, smtp):
    _action(db, org, days=5)
    _run(db, generate=True)
    a2 = _action(db, org, "resp2", days=5)
    _run(db, today=MONDAY)
    (n,) = _notes(db, action_id=a2.id)
    n.email_status = "enviando"  # el proceso se cayó después de reclamarlo
    db.commit()
    before = len(smtp.messages)
    r = _run(db, today=MONDAY)
    db.refresh(n)
    assert (n.email_status, r.unconfirmed, len(smtp.messages)) == ("sin_confirmar", 1, before)


# ---------- descartes antes de enviar (§5.2) ----------


def _generate_only(db, today=SUNDAY):
    alerts.generate(db, today=today, now=NOW)


def test_deadline_discarded_if_closed_reassigned_or_rescheduled(db, org, smtp):
    closed = _action(db, org, days=5)
    reassigned = _action(db, org, days=5)
    rescheduled = _action(db, org, days=5)
    valid = _action(db, org, days=5)
    _generate_only(db)
    closed.status = Status.CANCELADA
    reassigned.responsible_id = org["resp2"].id
    rescheduled.due_date = SUNDAY + timedelta(days=40)
    db.commit()
    r = _run(db, generate=False)
    assert (r.discarded, r.sent) == (3, 1)
    assert {n.action_id for n in _notes(db, email_status="enviado")} == {valid.id}


def test_deadline_discarded_if_plan_no_longer_active(db, org):
    _action(db, org, days=5)
    _generate_only(db)
    org["plan"].status = "cerrado"
    db.commit()
    assert _run(db, generate=False).discarded == 1


def test_recipient_inactive_or_without_email_is_discarded(db, org, smtp):
    _action(db, org, days=5)
    _action(db, org, "resp2", days=5)
    _generate_only(db)
    org["resp"].active = False
    org["resp2"].email = None
    db.commit()
    r = _run(db, generate=False)
    assert (r.discarded, r.sent, smtp.messages) == (2, 0, [])


@pytest.mark.usefixtures("evidences_on")  # flujo con evidencias
def test_review_notice_discarded_once_approved_but_result_always_sent(db, org, smtp):
    a = f.action(db, org["sso"], org["resp"], plan=org["plan"])
    f.evidence(db, a, org["resp"])
    actions_svc.transition(db, org["resp"], a.id, Status.EN_REVISION, comment=None, today=SUNDAY)
    actions_svc.transition(db, org["coord"], a.id, Status.COMPLETADA, comment=None, today=SUNDAY)
    actions_svc.transition(db, org["coord2"], a.id, Status.EN_PROGRESO, comment="Reabrir", today=SUNDAY)
    r = _run(db, generate=False)
    statuses = {(n.user_id, n.kind): n.email_status for n in _notes(db)}
    assert statuses[(org["coord"].id, "por_revisar")] == "descartado"
    assert statuses[(org["coord2"].id, "por_revisar")] == "descartado"
    assert statuses[(org["resp"].id, "aprobada")] == "enviado"  # informa del resultado aunque se reabrió
    assert r.sent == 1


def test_assigned_discarded_after_reassignment(db, org):
    a = actions_svc.create(
        db,
        org["coord"],
        org["plan"].id,
        today=SUNDAY,
        action_text="x",
        due_date=SUNDAY + timedelta(days=60),
        responsible_id=org["resp"].id,
    )
    actions_svc.update(db, org["coord"], a.id, {"responsible_id": org["resp2"].id})
    _run(db, generate=False)
    statuses = {n.user_id: n.email_status for n in _notes(db, kind="asignada")}
    assert statuses == {org["resp"].id: "descartado", org["resp2"].id: "enviado"}


def test_bulk_reschedule_sends_one_email_per_responsible(db, org, smtp):
    a1 = _action(db, org, "resp", days=10)
    a2 = _action(db, org, "resp", days=12)
    a3 = _action(db, org, "resp2", days=10)
    ids = [a1.id, a2.id, a3.id]
    actions_svc.reschedule(db, org["coord"], org["plan"].id, ids, date(2027, 1, 22), reason=SECRET)
    r = _run(db, generate=False)
    assert r.sent == 2
    assert {n.user_id: n.email_status for n in _notes(db, kind="fechas_cambiadas")} == {
        org["resp"].id: "enviado",
        org["resp2"].id: "enviado",
    }
    bodies = "\n".join(_bodies(smtp))
    assert "2 acción(es) a tu cargo · nueva fecha límite 22/01/2027" in bodies
    assert SECRET not in bodies  # el motivo nunca va en correos


def test_bulk_reschedule_discarded_when_nothing_still_applies(db, org):
    keep = _action(db, org, "resp", days=10)
    moved_again = _action(db, org, "resp2", days=10)
    done = _action(db, org, "resp2", days=10)
    actions_svc.reschedule(
        db, org["coord"], org["plan"].id, [keep.id, moved_again.id, done.id], date(2027, 1, 22), reason="Motivo"
    )
    # resp2: una se volvió a mover a mano y la otra se completó: su aviso ya no aplica.
    actions_svc.update(db, org["coord"], moved_again.id, {"due_date": date(2027, 2, 5)}, reason="Otra fecha")
    done.status = Status.COMPLETADA
    db.commit()
    _run(db, generate=False)
    statuses = {n.user_id: n.email_status for n in _notes(db, kind="fechas_cambiadas")}
    assert statuses == {org["resp"].id: "enviado", org["resp2"].id: "descartado"}


# ---------- resúmenes semanales ----------


def test_weekly_summaries_on_monday(db, org, smtp):
    _action(db, org, days=-3, today=MONDAY)  # vencida
    _action(db, org, "resp2", days=5, today=MONDAY)  # por vencer
    _action(db, org, "resp_rh", days=40, plan="plan_rh", today=MONDAY)
    _run(db, today=MONDAY)
    summaries = {(n.user_id, n.kind) for n in _notes(db) if n.kind.startswith("resumen")}
    assert summaries == {
        (org["jefe"].id, "resumen_departamento"),
        (org["coord"].id, "resumen_planta"),
        (org["coord2"].id, "resumen_planta"),
        (org["gerencia"].id, "resumen_planta"),
    }
    jefe_mail = next(m for m in smtp.messages if m["To"] == org["jefe"].email)
    text = jefe_mail.get_body(("plain",)).get_content()
    assert "RESUMEN SEMANAL · Departamento SSO" in text and "Vencidas (1)" in text and "Por vencer (1)" in text
    assert "Responsable Uno" in text and "Responsable Dos" in text
    plant_mail = next(m for m in smtp.messages if m["To"] == org["gerencia"].email)
    plant_text = plant_mail.get_body(("plain",)).get_content()
    assert "Departamento RH" in plant_text and "Departamento SSO" in plant_text and "Total de planta" in plant_text


def test_admin_gets_no_summary_even_with_a_jefe_membership(db, org, smtp):
    """El admin actúa como Aprobador (2026-12-05) pero es la cuenta de soporte: ni resumen de planta ni de jefe."""
    admin = f.user(db, "admin")
    admin_jefe = f.user(db, "admin", {org["sso"]: "jefe"})
    _action(db, org, days=-3, today=MONDAY)
    _run(db, today=MONDAY)
    assert not {n.user_id for n in _notes(db)} & {admin.id, admin_jefe.id}
    assert not {m["To"] for m in smtp.messages} & {admin.email, admin_jefe.email}


def test_summaries_only_once_per_week_and_after_a_missed_monday(db, org):
    _action(db, org, days=40)
    _run(db)  # domingo: el sábado ya se generó la semana W41 → sin resúmenes
    _run(db, today=MONDAY + timedelta(days=1))  # lunes caído: martes es la primera de W42
    _run(db, today=MONDAY + timedelta(days=2))  # miércoles: nada
    weeks = sorted(n.dedupe_key.rsplit(":", 1)[1] for n in _notes(db, kind="resumen_planta"))
    assert weeks == ["2026-W42"] * 3


def test_no_summaries_without_open_actions(db, org):
    _action(db, org, days=-3, status=Status.COMPLETADA)
    _run(db, today=MONDAY)
    assert [n for n in _notes(db) if n.kind.startswith("resumen")] == []


# ---------- auditoría (§5.6) ----------


def test_audit_entries_only_when_something_happened(db, org):
    """La generación se audita en su misma transacción (con lo creado); el envío, una entrada por ejecución que
    envió, falló, descartó o se detuvo. Las ejecuciones vacías no dejan rastro (§5.6)."""

    def entries():
        return list(db.scalars(select(AuditLog).where(AuditLog.entity == "alert_run").order_by(AuditLog.id)))

    _run(db, generate=False)
    assert entries() == []
    _action(db, org, days=5)
    r = _run(db)
    gen, run = entries()
    assert (gen.event, gen.user_id, gen.entity_id) == ("generate", None, r.run_id)
    assert gen.diff == {"dia": "2026-10-11", "creados": 1}
    assert (run.event, run.user_id, run.entity_id) == ("run", None, r.run_id)
    assert run.diff["enviados"] == 1 and org["resp"].email not in str(run.diff)
    _run(db)  # nada nuevo: sin entrada
    assert len(entries()) == 2


def test_generation_is_audited_even_if_sending_crashes(db, org, monkeypatch):
    _action(db, org, days=5)

    def boom(*a, **k):
        raise RuntimeError("fallo inesperado durante el envío")

    monkeypatch.setattr(alerts, "send_pending", boom)
    with pytest.raises(RuntimeError):
        _run(db)
    db.rollback()
    assert [e.event for e in db.scalars(select(AuditLog).where(AuditLog.entity == "alert_run"))] == ["generate"]


def test_server_unavailable_stops_without_spending_attempts(db, org, smtp):
    _action(db, org, days=5)
    _action(db, org, "resp2", days=5)
    smtp.fail_next(smtplib.SMTPServerDisconnected("x"))
    r = _run(db)
    assert (r.sent, r.failed, r.server_unavailable, r.stopped_code) == (0, 0, "conexion", None)
    assert all((n.email_status, n.attempts) == ("pendiente", 0) for n in _notes(db))
    assert "no disponible" in r.summary_line()
    assert _run(db).sent == 2


def test_sender_refused_stops_the_whole_run(db, org, smtp):
    """MAIL_FROM rechazado es un problema de la cuenta, no del destinatario: no marca fallida la cola."""
    _action(db, org, days=5)
    _action(db, org, "resp2", days=5)
    smtp.fail_next(smtplib.SMTPSenderRefused(553, b"5.7.1 sender not allowed", "avisos@example.com"))
    r = _run(db)
    assert (r.stopped_code, r.failed) == ("5.7.1", 0)
    assert all(n.email_status == "pendiente" for n in _notes(db))


# ---------- privacidad ----------


@pytest.mark.usefixtures("evidences_on")  # flujo con evidencias
def test_no_action_finding_or_comment_text_in_emails_or_logs(db, org, smtp, caplog):
    caplog.set_level(logging.DEBUG)
    a = _action(db, org, days=0)
    a.action_text = f"Acción {SECRET}"
    a.finding = f"Hallazgo {SECRET}"
    a.expected_evidence = f"Evidencia {SECRET}"
    db.commit()
    f.evidence(db, a, org["resp"])
    actions_svc.transition(db, org["resp"], a.id, Status.EN_REVISION, comment=None, today=SUNDAY)
    actions_svc.transition(db, org["coord"], a.id, Status.EN_PROGRESO, comment=f"Rechazo {SECRET}", today=SUNDAY)
    _run(db, today=MONDAY)
    bodies = _bodies(smtp)
    assert len(smtp.messages) >= 3
    assert all(SECRET not in b for b in bodies)
    logs = caplog.text
    assert SECRET not in logs
    for u in (org["resp"], org["coord"], org["coord2"], org["jefe"], org["gerencia"]):
        assert u.email not in logs and u.full_name not in logs


# ---------- simulación y comando ----------


def test_simulation_counts_without_writing_or_sending(db, org, smtp):
    _action(db, org, days=5)
    r = _run(db, simulate=True)
    assert (r.created, r.pending, r.simulated) == (1, 1, True)
    assert _notes(db) == [] and smtp.messages == [] and db.scalar(select(func.count(AlertRun.id))) == 1
    assert "simulación" in r.summary_line()


@pytest.fixture
def session_factory(db):
    return sessionmaker(bind=db.get_bind(), expire_on_commit=False)


def test_cli_generates_from_alerts_time_in_plant_time(db, org, smtp, session_factory, capsys):
    _action(db, org, days=5)
    early = datetime(2026, 10, 11, 6, 29, tzinfo=_settings().tz)
    assert cli.main([], settings=_settings(), session_factory=session_factory, plant_now=early) == 0
    assert "Aún no son las 06:30" in capsys.readouterr().out and _notes(db) == []
    on_time = datetime(2026, 10, 11, 6, 30, tzinfo=_settings().tz)
    assert cli.main([], settings=_settings(), session_factory=session_factory, plant_now=on_time) == 0
    assert "creados 1, enviados 1" in capsys.readouterr().out


def test_cli_simulated_date_and_ignore_hour_in_development(db, org, smtp, session_factory, capsys):
    _action(db, org, days=5, today=date(2026, 11, 23))
    early = datetime(2026, 10, 11, 1, 0, tzinfo=_settings().tz)
    args = ["--fecha", "2026-11-23", "--ignorar-hora"]
    assert cli.main(args, settings=_settings(), session_factory=session_factory, plant_now=early) == 0
    assert [n.for_date for n in _notes(db, kind="por_vencer")] == [date(2026, 11, 23)]


@pytest.mark.parametrize("args", [["--fecha", "2026-11-23"], ["--ignorar-hora"]])
def test_cli_dev_options_refused_in_production(session_factory, capsys, args):
    prod = SimpleNamespace(env="production")
    assert cli.main(args, settings=prod, session_factory=session_factory) == 2
    assert "solo para desarrollo" in capsys.readouterr().err


def test_cli_refuses_non_local_server_in_development(session_factory, smtp, capsys):
    assert cli.main([], settings=_settings(smtp_host="smtp.gmail.com"), session_factory=session_factory) == 2
    assert "servidor SMTP local" in capsys.readouterr().err and smtp.connections == []


def test_cli_exit_code_when_smtp_stops(db, org, smtp, session_factory):
    _action(db, org, days=5)
    smtp.fail_next(smtplib.SMTPAuthenticationError(535, b"5.7.8 bad"))
    now = datetime(2026, 10, 11, 9, 0, tzinfo=_settings().tz)
    assert cli.main([], settings=_settings(), session_factory=session_factory, plant_now=now) == 1


# ---------- fotos de la evolución (§4.2) ----------


def test_cli_takes_the_daily_photos_before_alerts_time(db, org, smtp, session_factory, capsys):
    from app.models import ActionSnapshot, AuditLog

    a = _action(db, org, days=5)
    db.add(
        AuditLog(
            entity="action",
            entity_id=a.id,
            event="create",
            user_id=None,
            diff={"status": [None, "pendiente"], "due_date": [None, a.due_date.isoformat()]},
            at=datetime(2026, 10, 9, 15, 0, tzinfo=UTC).replace(tzinfo=None),
        )
    )
    db.commit()
    early = datetime(2026, 10, 11, 0, 10, tzinfo=_settings().tz)  # antes de ALERTS_TIME: las fotos no esperan
    assert cli.main([], settings=_settings(), session_factory=session_factory, plant_now=early) == 0
    assert "Fotos de la evolución: 2 día(s), 2 fila(s)." in capsys.readouterr().out
    assert sorted(s.day for s in db.scalars(select(ActionSnapshot))) == [date(2026, 10, 9), date(2026, 10, 10)]
    assert cli.main([], settings=_settings(), session_factory=session_factory, plant_now=early) == 0
    assert "Fotos de la evolución: 0 día(s), 0 fila(s)." in capsys.readouterr().out


def test_cli_photo_failure_does_not_stop_the_alerts(db, org, smtp, session_factory, capsys, monkeypatch, caplog):
    from app.services import progress_history

    def boom(*a, **kw):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(progress_history, "take", boom)
    _action(db, org, days=5)
    on_time = datetime(2026, 10, 11, 6, 30, tzinfo=_settings().tz)
    with caplog.at_level(logging.ERROR, logger="app.alerts"):
        assert cli.main([], settings=_settings(), session_factory=session_factory, plant_now=on_time) == 0
    assert "creados 1, enviados 1" in capsys.readouterr().out
    assert "RuntimeError" in caplog.text and SECRET not in caplog.text

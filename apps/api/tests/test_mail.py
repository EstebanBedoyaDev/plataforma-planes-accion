"""Correo (reglas-negocio §5.3): plantillas, clasificación de errores SMTP, protección de desarrollo y mail-test."""

import smtplib
import ssl
from datetime import date

import pytest

from app.cli import mail_test
from app.config import Settings
from app.domain.alerts import NoticeKind
from app.domain.condition import Condition
from app.mail_templates import (
    ActionLine,
    DepartmentSummary,
    Digest,
    ListedAction,
    PlantSummary,
    SummaryRow,
    render_digest,
    render_test,
    subject,
)
from app.mailer import MailNotAllowed, Outcome, SendFailure, SmtpSender, classify, ensure_allowed

SENDER = "Planes de acción <avisos@example.com>"
TO = "persona@example.com"
EVIL = '<script>alert("x")</script> & "Plan"'


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, secret_key="k" * 40, **kw)


def _line(**kw) -> ActionLine:
    base = {
        "kind": NoticeKind.POR_VENCER,
        "department": "Seguridad y Salud Ocupacional",
        "plan_title": "Plan SSO 2026",
        "link": "http://localhost:5173/planes/3?accion=7",
        "seq": 4,
        "due_date": date(2026, 10, 26),
        "condition": Condition.POR_VENCER,
        "days": 15,
    }
    return ActionLine(**{**base, **kw})


def _parts(msg) -> tuple[str, str]:
    text = msg.get_body(("plain",)).get_content()
    html = msg.get_body(("html",)).get_content()
    return text, html


# ---------- plantillas ----------


def test_digest_has_plain_text_and_html_with_minimal_content():
    msg = render_digest(Digest(lines=[_line()]), sender=SENDER, to=TO)
    text, html = _parts(msg)
    assert msg["Subject"] == "Agroaceite en Acción: 1 aviso nuevo"
    assert msg["Auto-Submitted"] == "auto-generated"
    assert msg["To"] == TO and msg["Message-ID"].endswith("@example.com>")
    for part in (text, html):
        assert "Seguridad y Salud Ocupacional" in part and "Plan SSO 2026" in part
        assert "26/10/2026" in part and "Por vencer" in part
        assert "http://localhost:5173/planes/3?accion=7" in part
    assert "<img" not in html and "src=" not in html  # sin imágenes ni píxeles de rastreo


def test_subject_counts_and_never_carries_user_data():
    assert subject(1) == "Agroaceite en Acción: 1 aviso nuevo"
    assert subject(3) == "Agroaceite en Acción: 3 avisos nuevos"
    msg = render_digest(Digest(lines=[_line(plan_title="Plan\r\nBcc: x@example.com")]), sender=SENDER, to=TO)
    assert "\n" not in msg["Subject"] and "Bcc" not in msg["Subject"]
    assert msg["Bcc"] is None


def test_user_data_is_escaped_in_html():
    lines = [_line(department=EVIL, plan_title=EVIL)]
    summary = DepartmentSummary(
        department=EVIL,
        cumplimiento=0.5,
        vencidas=[ListedAction(EVIL, 1, date(2026, 10, 1), EVIL, 'http://x/planes/1?accion=2&b="c"')],
        por_vencer=[],
        en_revision=2,
        link="http://x/indicadores",
    )
    _, html = _parts(render_digest(Digest(lines=lines, departments=[summary]), sender=SENDER, to=TO))
    assert "<script>" not in html
    assert "&lt;script&gt;" in html and "&amp;" in html
    assert 'href="http://x/planes/1?accion=2&amp;b=&quot;c&quot;"' in html


def test_days_and_dates_formats():
    lines = [
        _line(kind=NoticeKind.FALTAN_3, days=2, condition=Condition.POR_VENCER),
        _line(kind=NoticeKind.VENCIDA, days=-1, condition=Condition.VENCIDA, due_date=date(2026, 1, 5)),
        _line(kind=NoticeKind.ASIGNADAS_PLAN, seq=None, due_date=None, condition=None, days=None, count=3),
    ]
    text, _ = _parts(render_digest(Digest(lines=lines), sender=SENDER, to=TO))
    assert "faltan 2 días" in text and "1 día de atraso" in text and "05/01/2026" in text
    assert "3 acción(es) a tu cargo" in text


def test_rescheduled_in_bulk_shows_count_and_new_date_without_action_text():
    line = _line(
        kind=NoticeKind.FECHAS_CAMBIADAS, seq=None, due_date=date(2027, 1, 22), condition=None, days=None, count=4
    )
    text, html = _parts(render_digest(Digest(lines=[line]), sender=SENDER, to=TO))
    assert "Fechas límite reprogramadas" in text and "Fechas límite reprogramadas" in html
    assert "4 acción(es) a tu cargo · nueva fecha límite 22/01/2027" in text
    assert "nueva fecha límite 22/01/2027" in html
    assert "N.º" not in text


def test_summaries_render_department_and_plant():
    dept = DepartmentSummary(
        department="RH",
        cumplimiento=None,
        vencidas=[ListedAction("Plan RH", 2, date(2026, 10, 1), "Responsable Uno", "http://x/planes/1?accion=2")],
        por_vencer=[ListedAction("Plan RH", 3, date(2026, 10, 20), None, "http://x/planes/1?accion=3")],
        en_revision=1,
        link="http://x/indicadores",
    )
    plant = PlantSummary(
        rows=[SummaryRow("RH", 0.75, 1, 1, 1), SummaryRow("SSO", None, 0, 0, 0)],
        total=SummaryRow("Total de planta", 0.75, 1, 1, 1),
        link="http://x/indicadores",
    )
    msg = render_digest(Digest(departments=[dept], plant=plant), sender=SENDER, to=TO)
    text, html = _parts(msg)
    assert msg["Subject"] == "Agroaceite en Acción: 2 avisos nuevos"
    assert "SSO: cumplimiento — ·" in text and "75 %" in text and "Total de planta" in text
    assert "exigibles" not in text and "exigibles" not in html
    assert "Responsable Uno" in html and "Sin responsable" in html


def test_long_lists_show_at_most_20_and_how_many_more():
    """Planes grandes (fase 8, ~165 acciones): cada lista muestra como máximo 20 y luego "y N más en la plataforma"."""
    listed = [
        ListedAction("Plan Infra", n, date(2026, 10, 1), None, f"http://x/planes/1?accion={n}") for n in range(1, 31)
    ]
    dept = DepartmentSummary("Infra", 0.5, vencidas=listed, por_vencer=listed[:20], en_revision=0, link="http://x/i")
    lines = [_line(seq=n, link=f"http://x/planes/3?accion={n}") for n in range(1, 26)]
    text, html = _parts(render_digest(Digest(lines=lines, departments=[dept]), sender=SENDER, to=TO))
    for part in (text, html):
        assert "y 10 más en la plataforma" in part  # vencidas: 30 - 20
        assert "y 5 más en la plataforma" in part  # avisos de acciones: 25 - 20
        assert part.count("más en la plataforma") == 2  # por vencer (20) no se corta
        assert "accion=20" in part and "accion=21" not in part
    assert "Vencidas (30)" in text  # el total se sigue mostrando


def test_test_message_has_no_platform_data():
    msg = render_test(sender=SENDER, to=TO)
    text, _ = _parts(msg)
    assert msg["Auto-Submitted"] == "auto-generated" and "prueba" in msg["Subject"]
    assert "planes/" not in text


# ---------- clasificación de errores (solo el código, nunca el texto) ----------


@pytest.mark.parametrize(
    "exc,outcome,code",
    [
        (smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted"), Outcome.DETENER, "5.7.8"),
        (smtplib.SMTPAuthenticationError(534, b"Please log in"), Outcome.DETENER, "534"),
        (smtplib.SMTPDataError(550, b"5.4.5 Daily user sending quota exceeded"), Outcome.DETENER, "5.4.5"),
        (smtplib.SMTPSenderRefused(550, b"5.4.5 Daily user sending quota exceeded", "a@x"), Outcome.DETENER, "5.4.5"),
        (smtplib.SMTPDataError(421, b"4.7.0 Try again later"), Outcome.SERVIDOR, "4.7.0"),
        (smtplib.SMTPDataError(451, b"busy"), Outcome.TEMPORAL, "451"),
        (smtplib.SMTPDataError(554, b"5.7.1 rejected"), Outcome.PERMANENTE, "5.7.1"),
        (
            smtplib.SMTPRecipientsRefused({"persona@example.com": (550, b"5.1.1 persona@example.com no existe")}),
            Outcome.PERMANENTE,
            "5.1.1",
        ),
        (smtplib.SMTPServerDisconnected("Connection unexpectedly closed"), Outcome.SERVIDOR, "conexion"),
        (ConnectionRefusedError(111, "refused"), Outcome.SERVIDOR, "conexion"),
        (TimeoutError("timed out"), Outcome.SERVIDOR, "tiempo"),
        (smtplib.SMTPSenderRefused(553, b"5.7.1 sender not allowed", "a@x"), Outcome.DETENER, "5.7.1"),
        (smtplib.SMTPSenderRefused(451, b"4.3.0 try later", "a@x"), Outcome.SERVIDOR, "4.3.0"),
        (smtplib.SMTPNotSupportedError("STARTTLS extension not supported"), Outcome.DETENER, "no_soportado"),
        (ssl.SSLCertVerificationError("cert"), Outcome.SERVIDOR, "tls"),
        (ValueError("raro"), Outcome.TEMPORAL, "error"),
    ],
)
def test_classify(exc, outcome, code):
    failure = classify(exc)
    assert (failure.outcome, failure.code) == (outcome, code)
    assert len(failure.code) <= 20
    assert "persona@example.com" not in str(failure) and "quota" not in str(failure)


def test_sender_raises_only_the_code(smtp):
    smtp.fail_next(smtplib.SMTPRecipientsRefused({TO: (550, f"5.1.1 <{TO}> no existe".encode())}))
    with SmtpSender(_settings()) as s, pytest.raises(SendFailure) as e:
        s.send(render_test(sender=SENDER, to=TO))
    assert e.value.code == "5.1.1" and TO not in str(e.value)
    assert e.value.__cause__ is None and e.value.__suppress_context__


def test_sender_uses_tls_and_login(smtp):
    for security, ssl_, starttls in (("ssl", True, False), ("starttls", False, True)):
        settings = _settings(
            smtp_host="smtp.gmail.com",
            smtp_port=465,
            smtp_security=security,
            smtp_username="u@example.com",
            smtp_password="clave-app",
        )
        with SmtpSender(settings) as s:
            s.send(render_test(sender=SENDER, to=TO))
        info = smtp.connections[-1]
        assert (info["ssl"], info["starttls"], info["login"]) == (ssl_, starttls, ("u@example.com", "clave-app"))


def test_auth_error_on_login_stops(smtp):
    smtp.login_error = smtplib.SMTPAuthenticationError(535, b"5.7.8 bad credentials for u@example.com")
    settings = _settings(smtp_username="u@example.com", smtp_password="mala")
    with SmtpSender(settings) as s, pytest.raises(SendFailure) as e:
        s.send(render_test(sender=SENDER, to=TO))
    assert e.value.outcome == Outcome.DETENER and "mala" not in str(e.value)


# ---------- protección de desarrollo ----------


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1"])
def test_development_allows_local_server(host):
    ensure_allowed(_settings(smtp_host=host))


@pytest.mark.parametrize("host", ["smtp.gmail.com", "10.0.0.5", "mail.example.com"])
def test_development_rejects_non_local_server(host):
    with pytest.raises(MailNotAllowed, match="servidor SMTP local"):
        ensure_allowed(_settings(smtp_host=host))
    ensure_allowed(_settings(smtp_host=host), allow_external=True)  # solo mail-test, con bandera


# ---------- make mail-test ----------


def test_mail_test_sends_one_message_without_printing_the_address(smtp, capsys, monkeypatch):
    monkeypatch.setattr(mail_test, "get_settings", lambda: _settings())
    assert mail_test.main(["--para", TO]) == 0
    assert smtp.to() == [TO]
    out = capsys.readouterr()
    assert TO not in out.out + out.err and "enviado" in out.out


def test_mail_test_refuses_external_server_without_flag(smtp, capsys, monkeypatch):
    monkeypatch.setattr(mail_test, "get_settings", lambda: _settings(smtp_host="smtp.gmail.com"))
    assert mail_test.main(["--para", TO]) == 2
    assert smtp.messages == [] and "EXTERNO=1" in capsys.readouterr().err
    assert mail_test.main(["--para", TO, "--servidor-externo"]) == 0
    assert smtp.to() == [TO]


def test_mail_test_reports_only_the_smtp_code(smtp, capsys, monkeypatch):
    monkeypatch.setattr(mail_test, "get_settings", lambda: _settings(smtp_password="secreta-123"))
    smtp.fail_next(smtplib.SMTPDataError(550, f"5.4.5 quota for {TO}".encode()))
    assert mail_test.main(["--para", TO]) == 1
    out = capsys.readouterr()
    assert "5.4.5" in out.err and TO not in out.err and "secreta-123" not in out.err + out.out


@pytest.mark.parametrize("value", ["", "no-es-correo", "a@b\nBcc: c@d.com"])
def test_mail_test_validates_the_address(smtp, value, monkeypatch):
    monkeypatch.setattr(mail_test, "get_settings", lambda: _settings())
    assert mail_test.main(["--para", value]) == 2
    assert smtp.messages == []


def test_connection_failure_is_a_server_problem_not_the_message(smtp, monkeypatch):
    """Un fallo al conectar (antes de cualquier destinatario) es del servidor: no gasta intentos de ningún aviso."""

    def refuse(*a, **k):
        raise ConnectionRefusedError(111, "refused")

    monkeypatch.setattr(smtplib, "SMTP", refuse)
    with SmtpSender(_settings()) as s, pytest.raises(SendFailure) as e:
        s.send(render_test(sender=SENDER, to=TO))
    assert (e.value.outcome, e.value.code) == (Outcome.SERVIDOR, "conexion")

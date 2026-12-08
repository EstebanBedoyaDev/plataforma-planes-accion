"""Alerta «Los correos no están saliendo» (decisión del cliente, 2026-12-08; reglas-negocio §5.4): pendientes de más
de 2 horas o última ejecución con el envío detenido. Fechas fijas; sin datos personales en la respuesta."""

from datetime import UTC, datetime, timedelta

import pytest

from app.deps import utcnow_dep
from app.domain.mail_health import STALE_AFTER, MailAlert, mail_alert, run_went_wrong
from app.main import app
from app.models import AlertRun, Notification
from tests import factories as f

NOW = datetime(2026, 11, 30, 20, 0, tzinfo=UTC).replace(tzinfo=None)  # UTC naive (como utcnow) = 14:00 GT


def test_domain_threshold_is_strictly_more_than_two_hours():
    assert STALE_AFTER == timedelta(hours=2)
    base = {"pending": 3, "last_run_stopped": False, "now": NOW}
    assert mail_alert(oldest_pending_at=NOW - timedelta(hours=1, minutes=59), **base) is None
    assert mail_alert(oldest_pending_at=NOW - timedelta(hours=2), **base) is None
    old = NOW - timedelta(hours=2, minutes=1)
    assert mail_alert(oldest_pending_at=old, **base) == MailAlert(since=old, pending=3)


def test_domain_stopped_run_alerts_even_with_recent_pending():
    recent = NOW - timedelta(minutes=10)
    assert mail_alert(oldest_pending_at=recent, pending=1, last_run_stopped=True, now=NOW) == MailAlert(recent, 1)


def test_domain_nothing_pending_means_no_alert():
    assert mail_alert(oldest_pending_at=None, pending=0, last_run_stopped=True, now=NOW) is None


def _note(db, user, created_at, status="pendiente", key="k"):
    db.add(
        Notification(
            user_id=user.id, kind="asignada", dedupe_key=key, created_at=created_at, email_status=status, data={}
        )
    )
    db.commit()


def _run(db, *, stopped_code=None, finished=True, generated_for=None, sent=0, failed=0, discarded=0):
    db.add(
        AlertRun(
            started_at=NOW - timedelta(minutes=30),
            finished_at=NOW - timedelta(minutes=29) if finished else None,
            generated_for=generated_for,
            created=0,
            sent=sent,
            failed=failed,
            discarded=discarded,
            stopped_code=stopped_code,
        )
    )
    db.commit()


@pytest.fixture
def client(db, login_as):
    app.dependency_overrides[utcnow_dep] = lambda: NOW
    yield lambda u: login_as(u)
    app.dependency_overrides.pop(utcnow_dep, None)


@pytest.fixture
def coord(db):
    return f.user(db, "coordinador_planta")


def test_api_no_alert(db, client, coord):
    _note(db, coord, NOW - timedelta(hours=1))
    assert client(coord).get("/api/v1/estado-correos").json() == {"alerta": False, "desde": None, "pendientes": 0}


def test_api_alert_since_oldest_pending_in_plant_time(db, client, coord):
    _note(db, coord, NOW - timedelta(hours=3), key="a")  # 17:00 UTC = 11:00 en Guatemala
    _note(db, coord, NOW - timedelta(minutes=5), key="b")
    _note(db, coord, NOW - timedelta(days=2), status="enviado", key="c")  # no cuenta
    _note(db, coord, NOW - timedelta(days=2), status="fallido", key="d")  # no cuenta
    body = client(coord).get("/api/v1/estado-correos").json()
    assert body == {"alerta": True, "desde": "2026-11-30T11:00", "pendientes": 2}


def test_api_last_finished_run_stopped(db, client, coord):
    _note(db, coord, NOW - timedelta(minutes=20))
    _run(db, stopped_code="5.7.8")
    _run(db, finished=False, generated_for=NOW.date())  # generación sin envío: no cuenta como ejecución de envío
    assert client(coord).get("/api/v1/estado-correos").json()["alerta"] is True


def test_api_stopped_then_good_run_clears(db, client, coord):
    _note(db, coord, NOW - timedelta(minutes=20))
    _run(db, stopped_code="5.4.5")
    _run(db)
    assert client(coord).get("/api/v1/estado-correos").json()["alerta"] is False


@pytest.mark.parametrize("role", ["admin", "coordinador_planta"])
def test_api_admin_and_approver_see_it(db, client, role):
    u = f.user(db, role)
    assert client(u).get("/api/v1/estado-correos").status_code == 200
    assert client(u).get("/api/v1/auth/me").json()["permisos"]["ver_estado_correos"] is True


@pytest.mark.parametrize("kind", ["gerencia", "jefe", "usuario"])
def test_api_others_forbidden(db, client, kind):
    if kind == "jefe":
        u = f.user(db, memberships={f.dept(db, "SSO"): "jefe"})
    else:
        u = f.user(db, kind)
    assert client(u).get("/api/v1/estado-correos").status_code == 403
    assert client(u).get("/api/v1/auth/me").json()["permisos"]["ver_estado_correos"] is False


def test_domain_run_went_wrong():
    assert run_went_wrong(stopped_code="5.7.8", sent=3, failed=0)
    assert run_went_wrong(stopped_code=None, sent=0, failed=2)  # 4xx en cada correo: acaban en fallido antes de 2 h
    assert not run_went_wrong(stopped_code=None, sent=1, failed=2)
    assert not run_went_wrong(stopped_code=None, sent=0, failed=0)  # solo descartó o servidor no disponible


def test_api_since_crosses_plant_day(db, client, coord):
    app.dependency_overrides[utcnow_dep] = lambda: datetime(2026, 12, 1, 6, 0)  # noqa: DTZ001 (UTC naive)
    _note(db, coord, datetime(2026, 12, 1, 3, 0))  # noqa: DTZ001 03:00 UTC = 21:00 del 30/11 en Guatemala
    assert client(coord).get("/api/v1/estado-correos").json()["desde"] == "2026-11-30T21:00"


def test_api_exactly_two_hours_is_not_yet(db, client, coord):
    _note(db, coord, NOW - timedelta(hours=2))
    assert client(coord).get("/api/v1/estado-correos").json()["alerta"] is False


def test_api_all_failed_run_alerts(db, client, coord):
    _note(db, coord, NOW - timedelta(minutes=20))
    _run(db, failed=4)
    assert client(coord).get("/api/v1/estado-correos").json()["alerta"] is True


def test_api_stopped_then_server_unavailable_keeps_only_two_hour_rule(db, client, coord):
    _note(db, coord, NOW - timedelta(minutes=20))
    _run(db, stopped_code="5.7.8")
    _run(db)  # la siguiente no conectó (servidor no disponible): ni detenida ni fallida
    assert client(coord).get("/api/v1/estado-correos").json()["alerta"] is False
    _note(db, coord, NOW - timedelta(hours=3), key="viejo")
    assert client(coord).get("/api/v1/estado-correos").json()["alerta"] is True

"""Evolución del cumplimiento (reglas-negocio §4.2): fotos diarias del job, reconstrucción desde audit_log y API de
los tableros. Fechas fijas (PLANT_TZ = America/Guatemala, UTC-6); nunca el reloj real."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import event, func, select

from app.domain.condition import Status
from app.models import Action, ActionSnapshot, AuditLog, SnapshotRun
from app.services import progress_history as svc
from tests import factories as f

AS_OF = f.AS_OF  # 2026-10-11
D8, D9, D10 = date(2026, 10, 8), date(2026, 10, 9), date(2026, 10, 10)
NOW = datetime(2026, 10, 11, 14, 0, tzinfo=UTC).replace(tzinfo=None)  # UTC naive (como utcnow) = 08:00 en la planta


def at(d: date, hour_utc: int = 15) -> datetime:
    """Marca UTC naive; a las 15:00 UTC (09:00 en la planta) cae en el mismo día de la planta."""
    return datetime(d.year, d.month, d.day, hour_utc, tzinfo=UTC).replace(tzinfo=None)


def log(db, a: Action, when: datetime, ev: str, diff: dict) -> None:
    db.add(AuditLog(entity="action", entity_id=a.id, event=ev, user_id=None, diff=diff, at=when))
    db.commit()


def make(db, plan, *, created: datetime, status=Status.PENDIENTE, progress=None, due=date(2026, 10, 31), **kw):
    """Acción con su `create` en audit_log (estado inicial pendiente, sin avance) y el estado actual indicado."""
    a = Action(
        plan_id=plan.id,
        seq=db.scalar(select(func.count(Action.id))) + 1,
        action_text="Acción ficticia",
        start_date=date(2026, 10, 1),
        due_date=due,
        original_due_date=due,
        status=status,
        progress_pct=progress,
        **kw,
    )
    db.add(a)
    db.commit()
    log(
        db,
        a,
        created,
        "create",
        {
            "plan_id": [None, plan.id],
            "start_date": [None, "2026-10-01"],
            "due_date": [None, due.isoformat()],
            "status": [None, "pendiente"],
        },
    )
    return a


def snaps(db, action_id=None):
    q = select(ActionSnapshot).order_by(ActionSnapshot.day, ActionSnapshot.action_id)
    if action_id is not None:
        q = q.where(ActionSnapshot.action_id == action_id)
    return list(db.scalars(q))


@pytest.fixture
def plan(db):
    p = f.plan(db, f.dept(db, "SSO"))
    p.start_date = D8
    db.commit()
    return p


@pytest.fixture
def history(db, plan):
    """Creada el 8, 30 % el 9, cumplida el 10 (con 100 %)."""
    a = make(db, plan, created=at(D8), status=Status.COMPLETADA, progress=100)
    log(db, a, at(D9), "progress", {"progress_pct": [None, 30]})
    log(db, a, at(D10), "transition", {"status": ["pendiente", "completada"], "progress_pct": [30, 100]})
    return a


# ---------- job: fotos diarias ----------


def test_first_run_reconstructs_every_day_since_creation(db, history):
    r = svc.take(db, today=AS_OF, now=NOW)
    assert [(s.day, s.status, s.progress_pct) for s in snaps(db)] == [
        (D8, Status.PENDIENTE, None),
        (D9, Status.PENDIENTE, 30),
        (D10, Status.COMPLETADA, 100),
    ]
    runs = list(db.scalars(select(SnapshotRun).order_by(SnapshotRun.snapshot_for)))
    assert [(x.snapshot_for, x.actions, x.reconstructed) for x in runs] == [
        (D8, 1, True),
        (D9, 1, True),
        (D10, 1, False),
    ]
    assert (r.days, r.rows, r.reconstructed_plans, r.skipped_plans) == (3, 3, 1, [])


def test_run_is_audited_once_with_counts_only(db, history):
    svc.take(db, today=AS_OF, now=NOW)
    entries = list(db.scalars(select(AuditLog).where(AuditLog.entity == "snapshot_run")))
    assert len(entries) == 1
    e = entries[0]
    assert (e.event, e.user_id) == ("run", None)
    assert e.diff == {
        "desde": "2026-10-08",
        "hasta": "2026-10-10",
        "dias": 3,
        "filas": 3,
        "planes_reconstruidos": 1,
        "planes_sin_reconstruir": [],
    }


def test_second_run_same_day_writes_nothing_and_loads_nothing(db, history):
    svc.take(db, today=AS_OF, now=NOW)
    statements: list[str] = []
    bind = db.get_bind()
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(bind, "before_cursor_execute", listener)
    try:
        r = svc.take(db, today=AS_OF, now=NOW)
    finally:
        event.remove(bind, "before_cursor_execute", listener)
    assert (r.days, r.rows) == (0, 0)
    assert len(statements) == 1 and "snapshot_runs" in statements[0]  # solo el marcador
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.entity == "snapshot_run")) == 1


def test_next_day_photographs_yesterday_at_its_close(db, plan, history):
    svc.take(db, today=AS_OF, now=NOW)
    b = make(db, plan, created=at(AS_OF), progress=60)
    log(db, b, at(AS_OF, 16), "progress", {"progress_pct": [None, 60]})
    log(db, b, at(AS_OF + timedelta(days=1), 15), "progress", {"progress_pct": [60, 80]})  # ya del día 12
    b.progress_pct = 80
    db.commit()
    r = svc.take(db, today=AS_OF + timedelta(days=1), now=NOW + timedelta(days=1))
    assert (r.days, r.rows) == (1, 2)
    assert [(s.day, s.progress_pct) for s in snaps(db, b.id)] == [(AS_OF, 60)]
    run = db.scalar(select(SnapshotRun).where(SnapshotRun.snapshot_for == AS_OF))
    assert run.reconstructed is False


def test_skipped_days_are_filled_from_audit_log(db, history):
    svc.take(db, today=D9, now=NOW)  # foto del 8
    r = svc.take(db, today=AS_OF + timedelta(days=1), now=NOW)  # el cron no corrió el 10 ni el 11
    assert r.days == 3
    assert [(s.day, s.progress_pct) for s in snaps(db)] == [(D8, None), (D9, 30), (D10, 100), (AS_OF, 100)]
    flags = dict(db.execute(select(SnapshotRun.snapshot_for, SnapshotRun.reconstructed)).all())
    assert flags == {D8: False, D9: False, D10: False, AS_OF: False}  # relleno, no reconstrucción


def test_event_late_in_the_plant_evening_counts_for_that_day(db, plan):
    a = make(db, plan, created=at(D8), progress=40)
    log(
        db, a, datetime(2026, 10, 10, 5, 30, tzinfo=UTC).replace(tzinfo=None), "progress", {"progress_pct": [None, 40]}
    )  # 9 oct, 23:30 en la planta
    svc.take(db, today=AS_OF, now=NOW)
    assert [(s.day, s.progress_pct) for s in snaps(db)] == [(D8, None), (D9, 40), (D10, 40)]


def test_plan_whose_history_does_not_reproduce_starts_at_yesterday(db, plan, history):
    other = f.plan(db, plan.department)
    bad = make(db, other, created=at(D8), progress=50)  # avance cambiado sin audit_log
    log(db, bad, at(D9), "progress", {"progress_pct": [None, 30]})
    r = svc.take(db, today=AS_OF, now=NOW)
    assert [s.day for s in snaps(db, bad.id)] == [D10]
    assert [s.day for s in snaps(db, history.id)] == [D8, D9, D10]
    assert (r.reconstructed_plans, r.skipped_plans) == (1, [other.id])
    entry = db.scalar(select(AuditLog).where(AuditLog.entity == "snapshot_run"))
    assert entry.diff["planes_sin_reconstruir"] == [other.id]


def test_action_created_today_is_not_in_yesterdays_photo(db, plan, history):
    make(db, plan, created=at(AS_OF))
    svc.take(db, today=AS_OF, now=NOW)
    assert {s.action_id for s in snaps(db)} == {history.id}


def test_reschedule_is_kept_in_the_photo_dates(db, plan):
    a = make(db, plan, created=at(D8))
    a.due_date = date(2026, 11, 15)
    db.commit()
    log(db, a, at(D9), "update", {"due_date": ["2026-10-31", "2026-11-15"], "motivo": "lluvias"})
    svc.take(db, today=AS_OF, now=NOW)
    assert [(s.day, s.due_date) for s in snaps(db)] == [
        (D8, date(2026, 10, 31)),
        (D9, date(2026, 11, 15)),
        (D10, date(2026, 11, 15)),
    ]


def test_simulate_counts_without_writing(db, history):
    r = svc.take(db, today=AS_OF, now=NOW, simulate=True)
    assert (r.days, r.rows) == (3, 3)
    assert snaps(db) == [] and db.scalar(select(func.count(SnapshotRun.id))) == 0
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.entity == "snapshot_run")) == 0


def test_without_actions_nothing_is_written(db):
    r = svc.take(db, today=AS_OF, now=NOW)
    assert (r.days, r.rows) == (0, 0)
    assert db.scalar(select(func.count(SnapshotRun.id))) == 0


# ---------- API: evolución en los tableros ----------


@pytest.fixture
def api(db, plan, history, fixed_today, login_as):
    fixed_today(AS_OF)
    svc.take(db, today=AS_OF, now=NOW)
    coord = f.user(db, "coordinador_planta")
    return login_as(coord)


def test_plan_evolution_history_and_live_today(db, plan, history, api):
    open_today = make(db, plan, created=at(AS_OF), progress=50)  # hoy: 1 de 2 completadas
    assert open_today
    body = api.get(f"/api/v1/plans/{plan.id}/tablero/evolucion").json()
    assert body["inicio_plan"] == "2026-10-08"
    assert body["completa"] is True
    pts = body["puntos"]
    assert [p["fecha"] for p in pts] == ["2026-10-08", "2026-10-09", "2026-10-10", "2026-10-11"]
    assert [p["dia_plan"] for p in pts] == [1, 2, 3, 4]
    assert [p["cumplimiento"] for p in pts] == [0, 0, 1, 0.5]
    assert pts[1]["avance_reportado"] == pytest.approx(0.3)
    assert pts[-1]["avance_reportado"] == pytest.approx(0.75)
    assert pts[-1]["total"] == 2
    assert pts[0]["esperado"] == pytest.approx(7 / 30)  # del 1 al 31 de octubre, día 8


def test_plan_evolution_ignores_status_and_condition_filters(db, plan, history, api):
    make(db, plan, created=at(D8))
    full = api.get(f"/api/v1/plans/{plan.id}/tablero/evolucion").json()
    filtered = api.get(f"/api/v1/plans/{plan.id}/tablero/evolucion?estado=completada&condicion=cumplida").json()
    assert filtered["puntos"] == full["puntos"]
    assert (full["filtros_ignorados"], filtered["filtros_ignorados"]) == ([], ["estado", "condicion"])


def test_plan_evolution_applies_data_filters(db, plan, history, api):
    make(db, plan, created=at(D8), priority="alta")
    body = api.get(f"/api/v1/plans/{plan.id}/tablero/evolucion?prioridad=alta").json()
    assert {p["total"] for p in body["puntos"]} == {1}
    assert body["puntos"][-1]["cumplimiento"] == 0


def test_plan_evolution_without_photos_starts_today(db, plan, fixed_today, login_as):
    fixed_today(AS_OF)
    make(db, plan, created=at(D8))
    body = login_as(f.user(db, "coordinador_planta")).get(f"/api/v1/plans/{plan.id}/tablero/evolucion").json()
    assert body["completa"] is False
    assert [p["fecha"] for p in body["puntos"]] == ["2026-10-11"]


def test_partial_history_starts_where_every_action_has_photos(db, plan, history, fixed_today, login_as):
    fixed_today(AS_OF)
    other = make(db, plan, created=at(D8))
    svc.take(db, today=AS_OF, now=NOW)
    api = login_as(f.user(db, "coordinador_planta"))
    db.query(ActionSnapshot).filter(ActionSnapshot.action_id == other.id, ActionSnapshot.day < D10).delete()
    db.commit()
    body = api.get(f"/api/v1/plans/{plan.id}/tablero/evolucion").json()
    assert body["completa"] is False
    assert body["desde"] == "2026-10-10"
    assert [p["fecha"] for p in body["puntos"]] == ["2026-10-10", "2026-10-11"]


def test_plan_evolution_hidden_plan_is_404(db, plan, history, fixed_today, login_as):
    fixed_today(AS_OF)
    outsider = f.user(db, memberships={f.dept(db, "RH"): "jefe"})
    assert login_as(outsider).get(f"/api/v1/plans/{plan.id}/tablero/evolucion").status_code == 404


def test_scope_evolution_uses_active_plans_and_area_scope(db, plan, history, api):
    rh = f.dept(db, "RH")
    rh_plan = f.plan(db, rh)
    make(db, rh_plan, created=at(AS_OF))
    draft = f.plan(db, plan.department, status="borrador")
    make(db, draft, created=at(AS_OF))
    whole = api.get("/api/v1/tablero/evolucion").json()
    assert whole["puntos"][-1]["total"] == 2  # SSO activo + RH; el borrador no
    assert whole["inicio_plan"] == "2026-10-08"
    only_sso = api.get(f"/api/v1/tablero/evolucion?areas={plan.department_id}").json()
    assert only_sso["puntos"][-1]["total"] == 1
    assert [p["cumplimiento"] for p in only_sso["puntos"]] == [0, 0, 1, 1]


def test_scope_evolution_by_kind(db, plan, history, api):
    plan.department.kind = "infraestructura"
    db.commit()
    assert api.get("/api/v1/tablero/evolucion?tipo=areas").json()["puntos"][-1]["total"] == 0
    assert api.get("/api/v1/tablero/evolucion?tipo=infraestructura").json()["puntos"][-1]["total"] == 1


def test_evolution_is_read_only(db, plan, history, api):
    before = db.scalar(select(func.count(AuditLog.id)))
    api.get(f"/api/v1/plans/{plan.id}/tablero/evolucion")
    api.get("/api/v1/tablero/evolucion")
    assert db.scalar(select(func.count(AuditLog.id))) == before


def test_history_written_by_the_real_services_reproduces_the_current_state(db, plan):
    """Garantía de la reconstrucción: los diffs de create, progress, reprogramar, transition y reabrir bastan."""
    from freezegun import freeze_time

    from app.services import actions as actions_svc

    today = AS_OF
    clock = freeze_time(NOW)  # los servicios marcan `audit_log.at` con utcnow(): 08:00 del 11 en la planta
    clock.start()
    plan.start_date = today - timedelta(days=30)
    db.commit()
    coord, coord2 = f.user(db, "coordinador_planta"), f.user(db, "coordinador_planta")
    resp = f.user(db, memberships={plan.department: "responsable"})
    a = actions_svc.create(
        db, coord, plan.id, today=today, action_text="x", due_date=today + timedelta(days=20), responsible_id=resp.id
    )
    b = actions_svc.create(db, coord, plan.id, today=today, action_text="y", due_date=today + timedelta(days=10))
    actions_svc.update_progress(db, resp, a.id, 40)
    actions_svc.transition(db, resp, a.id, Status.EN_PROGRESO, comment=None, today=today)
    actions_svc.reschedule(db, coord, plan.id, [a.id, b.id], today + timedelta(days=40), reason="lluvias")
    actions_svc.transition(db, coord, a.id, Status.COMPLETADA, comment=None, today=today)
    actions_svc.transition(db, coord2, a.id, Status.EN_PROGRESO, comment="Falta la firma", today=today)
    actions_svc.transition(db, coord, b.id, Status.CANCELADA, comment="Duplicada", today=today)

    clock.stop()
    r = svc.take(db, today=today + timedelta(days=1), now=NOW)
    assert (r.reconstructed_plans, r.skipped_plans) == (1, [])
    got = {s.action_id: (s.status, s.progress_pct, s.due_date) for s in snaps(db)}
    db.refresh(a)
    db.refresh(b)
    assert got == {
        a.id: (Status.EN_PROGRESO, a.progress_pct, today + timedelta(days=40)),
        b.id: (Status.CANCELADA, None, today + timedelta(days=40)),
    }


def test_action_created_after_the_last_photo_does_not_cut_the_series(db, plan, history, fixed_today, login_as):
    """De madrugada (antes de que corra el job) o si el job falló: una acción nueva sin fotos no borra la historia."""
    fixed_today(AS_OF + timedelta(days=1))
    svc.take(db, today=AS_OF, now=NOW)  # fotos hasta el 10
    make(db, plan, created=at(AS_OF))  # creada el 11; el job del 12 aún no corre
    body = login_as(f.user(db, "coordinador_planta")).get(f"/api/v1/plans/{plan.id}/tablero/evolucion").json()
    assert body["completa"] is True
    assert [p["fecha"] for p in body["puntos"]] == ["2026-10-08", "2026-10-09", "2026-10-10", "2026-10-12"]


def test_every_audited_action_event_is_followed_by_the_photos():
    """Si un servicio cambia una acción con un evento nuevo, el rebobinado lo ignoraría en silencio: debe sumarse a
    `progress_history.EVENTS` (o ser de los que no tocan estado, avance ni fechas)."""
    import re
    from pathlib import Path

    not_tracked: set[str] = set()  # eventos de acción que no cambian los campos seguidos (hoy, ninguno)
    pattern = re.compile(r'entity="action",\s*entity_id=[^,]+,\s*event="(\w+)"')
    found = {
        m.group(1)
        for path in Path(svc.__file__).parent.glob("*.py")
        for m in pattern.finditer(path.read_text(encoding="utf-8"))
    }
    assert found
    assert found <= set(svc.EVENTS) | not_tracked

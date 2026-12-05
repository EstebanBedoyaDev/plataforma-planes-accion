"""Evolución del cumplimiento (reglas-negocio §4.2): rebobinar, reproducir y series. Puro, fechas fijas."""

from datetime import date, timedelta

import pytest

from app.domain import progress_history as h
from app.domain.condition import Status

AS_OF = date(2026, 10, 11)
D1, D2, D3 = AS_OF - timedelta(days=3), AS_OF - timedelta(days=2), AS_OF - timedelta(days=1)


def state(status=Status.PENDIENTE, progress=None, start=date(2026, 10, 1), due=date(2026, 10, 31)):
    return h.ActionState(status=status, progress_pct=progress, start_date=start, due_date=due)


def created(day, s=None, event="create"):
    s = s or state()
    return h.change_from_diff(
        day,
        event,
        {
            "plan_id": [None, 1],
            "status": [None, s.status.value],
            "start_date": [None, s.start_date.isoformat() if s.start_date else None],
            "due_date": [None, s.due_date.isoformat()],
            "action_text": [None, "nunca se usa"],
        },
    )


# ---------- diffs de audit_log ----------


def test_change_from_diff_keeps_only_tracked_fields_and_parses_values():
    c = h.change_from_diff(
        D2, "transition", {"status": ["en_progreso", "completada"], "progress_pct": [40, 100], "comentario": "x"}
    )
    assert c.day == D2
    assert dict(c.fields) == {"status": (Status.EN_PROGRESO, Status.COMPLETADA), "progress_pct": (40, 100)}
    u = h.change_from_diff(D2, "update", {"due_date": ["2026-10-31", "2026-11-15"], "motivo": "lluvias"})
    assert dict(u.fields) == {"due_date": (date(2026, 10, 31), date(2026, 11, 15))}


def test_change_without_tracked_fields_is_ignored():
    assert h.change_from_diff(D2, "update", {"responsible_id": [1, 2]}) is None


# ---------- rebobinar (foto al cierre de un día) ----------


def test_rewind_undoes_changes_after_the_day_in_reverse_order():
    current = state(Status.COMPLETADA, 100)
    after = [
        h.change_from_diff(AS_OF, "progress", {"progress_pct": [None, 40]}),
        h.change_from_diff(AS_OF, "transition", {"status": ["pendiente", "completada"], "progress_pct": [40, 100]}),
    ]
    assert h.rewind(current, after) == state(Status.PENDIENTE, None)


def test_rewind_without_changes_is_the_current_state():
    assert h.rewind(state(progress=30), []) == state(progress=30)


def test_rewind_past_creation_means_it_did_not_exist():
    assert h.rewind(state(), [created(AS_OF)]) is None
    assert h.rewind(state(), [created(AS_OF, event="import")]) is None


def test_rewind_restores_previous_due_date_for_expected_progress():
    current = state(due=date(2026, 11, 15))
    after = [h.change_from_diff(AS_OF, "update", {"due_date": ["2026-10-31", "2026-11-15"]})]
    assert h.rewind(current, after).due_date == date(2026, 10, 31)


# ---------- reproducir (¿la historia es fiable?) ----------


def test_replay_reproduces_the_current_state():
    changes = [
        created(D1),
        h.change_from_diff(D2, "progress", {"progress_pct": [None, 50]}),
        h.change_from_diff(D3, "transition", {"status": ["pendiente", "en_progreso"]}),
    ]
    assert h.replay(changes) == state(Status.EN_PROGRESO, 50)
    assert h.consistent(state(Status.EN_PROGRESO, 50), changes)


def test_replay_needs_a_creation_first():
    assert h.replay([h.change_from_diff(D2, "progress", {"progress_pct": [None, 50]})]) is None


def test_replay_detects_a_change_outside_audit_log():
    # el "antes" no coincide con lo que había: alguien cambió el avance sin pasar por el servicio
    changes = [created(D1), h.change_from_diff(D2, "progress", {"progress_pct": [20, 50]})]
    assert h.replay(changes) is None
    assert not h.consistent(state(progress=50), changes)


def test_consistent_fails_when_final_state_differs():
    assert not h.consistent(state(progress=70), [created(D1)])


# ---------- punto de un día ----------


def test_day_point_three_series():
    day = date(2026, 10, 16)  # 15 de 30 días: esperado 0.5 en las abiertas
    states = [
        state(Status.COMPLETADA, 100),  # cuenta 100 % reportado
        state(Status.EN_PROGRESO, 40),
        state(Status.PENDIENTE, None),  # sin dato = 0
        state(Status.CANCELADA, 80),  # fuera de todo
    ]
    p = h.day_point(states, day)
    assert (p.total, p.completadas) == (3, 1)
    assert p.cumplimiento == pytest.approx(1 / 3)
    assert p.avance_reportado == pytest.approx((1 + 0.4 + 0) / 3)
    assert p.esperado == pytest.approx(0.5)


def test_day_point_reported_progress_of_open_action_never_reaches_100():
    assert h.day_point([state(Status.EN_PROGRESO, 100)], AS_OF).avance_reportado == pytest.approx(0.99)


def test_day_point_expected_includes_completed_and_uses_dates_of_that_day():
    early = state(Status.COMPLETADA, 100, start=date(2026, 10, 1), due=date(2026, 10, 5))  # ya debía estar: 1.0
    same_day = state(start=date(2026, 10, 20), due=date(2026, 10, 20))  # inicio = vencimiento, aún no: 0.0
    assert h.day_point([early, same_day], AS_OF).esperado == pytest.approx(0.5)


def test_day_point_without_actions_is_null():
    p = h.day_point([state(Status.CANCELADA)], AS_OF)
    assert (p.total, p.cumplimiento, p.avance_reportado, p.esperado) == (0, None, None, None)


# ---------- serie ----------


def test_series_history_then_live_today_with_plan_day():
    by_day = {D1: [state()], D2: [state(progress=50)], D3: [state(Status.COMPLETADA, 100), state()]}
    live = [state(Status.COMPLETADA, 100), state(Status.COMPLETADA, 100)]
    pts = h.series(by_day, live, today=AS_OF, since=D2, plan_start=D1)
    assert [p.day for p in pts] == [D2, D3, AS_OF]
    assert [p.plan_day for p in pts] == [2, 3, 4]
    assert [p.cumplimiento for p in pts] == [0, 0.5, 1]


def test_series_ignores_snapshots_of_today_or_later_and_before_since():
    by_day = {D1: [state()], AS_OF: [state(Status.CANCELADA)]}
    pts = h.series(by_day, [state()], today=AS_OF, since=D2, plan_start=None)
    assert [p.day for p in pts] == [AS_OF]
    assert pts[0].plan_day is None and pts[0].total == 1


def test_series_day_before_plan_start_has_no_plan_day():
    pts = h.series({D1: [state()]}, [state()], today=AS_OF, since=None, plan_start=D2)
    assert [p.plan_day for p in pts] == [None, 3]


def test_series_keeps_the_most_recent_days_up_to_the_cap():
    start = AS_OF - timedelta(days=h.MAX_DAYS + 10)
    by_day = {start + timedelta(days=i): [state()] for i in range(h.MAX_DAYS + 10)}
    pts = h.series(by_day, [state()], today=AS_OF, since=None, plan_start=None)
    assert len(pts) == h.MAX_DAYS
    assert pts[-1].day == AS_OF and pts[-2].day == D3


def test_replay_of_an_imported_completed_action_without_progress():
    imported = h.change_from_diff(
        D1,
        "import",
        {
            "status": [None, "completada"],
            "start_date": [None, None],
            "due_date": [None, "2026-10-05"],
            "import_batch_id": 3,
        },
    )
    current = h.ActionState(Status.COMPLETADA, None, None, date(2026, 10, 5))
    assert h.consistent(current, [imported])
    assert h.day_point([current], AS_OF).avance_reportado == 1  # completada = 100 % aunque no tenga avance

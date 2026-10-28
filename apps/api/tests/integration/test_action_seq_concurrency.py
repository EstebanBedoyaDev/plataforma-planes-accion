"""Concurrencia de acciones (MySQL real, bloqueo del plan): seq sin choques y cierre del plan frente a un alta."""

import threading
from datetime import date

import pytest
from alembic import command
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app.domain.condition import Status
from app.models import Action, AuditLog, Department, Plan, User
from app.services import actions, plans
from app.services.errors import Conflict

pytestmark = pytest.mark.mysql

THREADS = 10


@pytest.fixture
def factory(engine, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    factory = sessionmaker(engine, expire_on_commit=False)

    def _clean():
        with factory() as s:
            for model in (AuditLog, Action, Plan, User, Department):
                s.execute(delete(model))
            s.commit()

    _clean()
    yield factory
    _clean()


def test_concurrent_creates_get_consecutive_seq(factory):
    with factory() as s:
        dept = Department(code="SSO", name="Departamento SSO")
        coord = User(email="coord@example.com", full_name="Coordinación", global_role="coordinador_planta")
        s.add_all([dept, coord])
        s.flush()
        plan = Plan(department_id=dept.id, title="Plan SSO", start_date=date(2026, 10, 11))
        s.add(plan)
        s.commit()
        plan_id, coord_id = plan.id, coord.id

    barrier = threading.Barrier(THREADS)
    errors: list[Exception] = []

    def worker(i: int) -> None:
        with factory() as s:
            actor = s.get(User, coord_id)
            barrier.wait()
            try:
                actions.create(
                    s, actor, plan_id, today=date(2026, 10, 11), action_text=f"Acción {i}", due_date=date(2026, 12, 1)
                )
            except Exception as e:  # noqa: BLE001 — se reporta abajo
                errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    with factory() as s:
        seqs = sorted(s.scalars(select(Action.seq).where(Action.plan_id == plan_id)))
    assert seqs == list(range(1, THREADS + 1))


@pytest.mark.parametrize("round_", range(5))
def test_closing_plan_and_adding_action_at_once(factory, round_):
    """Cerrar el plan y crear una acción a la vez: gana uno y el otro recibe 409; nunca un plan cerrado con
    acciones abiertas."""
    with factory() as s:
        dept = Department(code=f"D{round_}", name="Departamento")
        coord = User(email=f"c{round_}@example.com", full_name="Coordinación", global_role="coordinador_planta")
        s.add_all([dept, coord])
        s.flush()
        plan = Plan(department_id=dept.id, title="Plan", start_date=date(2026, 10, 11))
        s.add(plan)
        s.flush()
        s.add(
            Action(
                plan_id=plan.id,
                seq=1,
                action_text="Hecha",
                due_date=date(2026, 12, 1),
                original_due_date=date(2026, 12, 1),
                status=Status.COMPLETADA,
            )
        )
        s.commit()
        plan_id, coord_id = plan.id, coord.id

    barrier = threading.Barrier(2)
    conflicts: list[str] = []

    def run(fn) -> None:
        with factory() as s:
            actor = s.get(User, coord_id)
            s.get(Plan, plan_id)  # instantánea previa al cerrojo
            barrier.wait()
            try:
                fn(s, actor)
            except Conflict as e:
                conflicts.append(e.mensaje)

    close = threading.Thread(target=run, args=(lambda s, a: plans.update(s, a, plan_id, {"status": "cerrado"}),))
    add = threading.Thread(
        target=run,
        args=(
            lambda s, a: actions.create(
                s, a, plan_id, today=date(2026, 10, 11), action_text="Nueva", due_date=date(2026, 12, 1)
            ),
        ),
    )
    close.start()
    add.start()
    close.join()
    add.join()

    assert len(conflicts) == 1
    with factory() as s:
        plan = s.get(Plan, plan_id)
        statuses = list(s.scalars(select(Action.status).where(Action.plan_id == plan_id)))
    if plan.status == "cerrado":
        assert statuses == [Status.COMPLETADA]
    else:
        assert sorted(statuses) == sorted([Status.COMPLETADA, Status.PENDIENTE])

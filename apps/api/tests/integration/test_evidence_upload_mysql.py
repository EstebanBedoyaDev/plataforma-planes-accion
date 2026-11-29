"""Subida de evidencias frente a cambios de estado simultáneos (MySQL real, docs/reglas-negocio.md §2.4).

La subida guarda el archivo sin bloqueos y luego bloquea plan -> acción -> evidencias, como `actions.transition`:
nunca un deadlock, nunca una evidencia pendiente en una acción cancelada y nunca un archivo sin fila ni al revés.
"""

import threading
import time
from datetime import date
from io import BytesIO

import pytest
from alembic import command
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app.domain.condition import Status
from app.models import Action, AuditLog, Comment, Department, Evidence, Plan, User, UserDepartment
from app.services import actions, evidences
from app.services.errors import Conflict
from tests import file_builders as fb

pytestmark = [pytest.mark.mysql, pytest.mark.usefixtures("evidences_on")]  # flujo con evidencias

AS_OF = date(2026, 10, 11)


@pytest.fixture
def factory(engine, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    factory = sessionmaker(engine, expire_on_commit=False)

    def _clean():
        with factory() as s:
            for model in (AuditLog, Comment, Evidence, Action, Plan, UserDepartment, User, Department):
                s.execute(delete(model))
            s.commit()

    _clean()
    yield factory
    _clean()


def _setup(factory, tag: str) -> tuple[int, int, int]:
    with factory() as s:
        dept = Department(code=f"S{tag}", name="Departamento SSO")
        resp = User(email=f"resp{tag}@example.com", full_name="Responsable", global_role="usuario")
        coord = User(email=f"coord{tag}@example.com", full_name="Aprobación", global_role="coordinador_planta")
        s.add_all([dept, resp, coord])
        s.flush()
        s.add(UserDepartment(user_id=resp.id, department_id=dept.id, role="responsable"))
        plan = Plan(department_id=dept.id, title="Plan", start_date=AS_OF, status="activo")
        s.add(plan)
        s.flush()
        action = Action(
            plan_id=plan.id,
            seq=1,
            action_text="Actualizar el procedimiento",
            responsible_id=resp.id,
            due_date=AS_OF,
            original_due_date=AS_OF,
            status=Status.EN_PROGRESO,
        )
        s.add(action)
        s.commit()
        return action.id, resp.id, coord.id


def _files(storage_dir) -> list[str]:
    return [p.name for p in storage_dir.glob("*") if p.is_file()] if storage_dir.exists() else []


def test_upload_waits_for_the_lock_and_sees_the_cancellation(factory, storage_dir):
    action_id, resp_id, coord_id = _setup(factory, "a")
    result: list[object] = []

    with factory() as other:
        # Otra sesión bloquea plan -> acción (orden de actions.transition) y la cancela sin confirmar todavía.
        plan_id = other.scalar(select(Action.plan_id).where(Action.id == action_id))
        other.get(Plan, plan_id, with_for_update=True)
        a = other.get(Action, action_id, with_for_update=True)
        a.status = Status.CANCELADA
        other.flush()

        def upload() -> None:
            with factory() as s:
                try:
                    result.append(evidences.upload(s, s.get(User, resp_id), action_id, BytesIO(fb.pdf()), "acta.pdf"))
                except Exception as e:  # noqa: BLE001 — se comprueba abajo
                    result.append(e)

        t = threading.Thread(target=upload)
        t.start()
        deadline = time.monotonic() + 10
        while not _files(storage_dir) and time.monotonic() < deadline:  # ya guardó el archivo: espera el cerrojo
            time.sleep(0.02)
        time.sleep(0.3)
        assert t.is_alive(), "la subida no esperó el cerrojo del plan"
        other.commit()
        t.join(timeout=30)

    (outcome,) = result
    assert isinstance(outcome, Conflict)
    with factory() as s:
        assert s.scalars(select(Evidence)).all() == []
    assert _files(storage_dir) == []


@pytest.mark.parametrize("round_", range(5))
def test_upload_and_cancel_at_once_never_deadlock(factory, storage_dir, round_):
    action_id, resp_id, coord_id = _setup(factory, f"r{round_}")
    barrier = threading.Barrier(2)
    errors: list[Exception] = []

    def run(fn) -> None:
        with factory() as s:
            barrier.wait()
            try:
                fn(s)
            except Conflict:
                pass  # perder la carrera es válido
            except Exception as e:  # noqa: BLE001 — deadlock u otro fallo: se reporta abajo
                errors.append(e)

    up = threading.Thread(
        target=run,
        args=(lambda s: evidences.upload(s, s.get(User, resp_id), action_id, BytesIO(fb.pdf()), "acta.pdf"),),
    )
    cancel = threading.Thread(
        target=run,
        args=(
            lambda s: actions.transition(
                s, s.get(User, coord_id), action_id, Status.CANCELADA, comment="Ya no aplica", today=AS_OF
            ),
        ),
    )
    up.start()
    cancel.start()
    up.join(timeout=60)
    cancel.join(timeout=60)

    assert errors == []
    with factory() as s:
        action = s.get(Action, action_id)
        rows = s.scalars(select(Evidence).where(Evidence.action_id == action_id)).all()
    assert action.status == Status.CANCELADA
    assert all(ev.review_status == "rechazada" for ev in rows)  # si la subida ganó, cancelar la rechazó
    assert sorted(_files(storage_dir)) == sorted(ev.storage_key for ev in rows)

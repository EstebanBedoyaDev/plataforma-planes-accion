"""Job de avisos contra MySQL real: ejecuciones simultáneas no duplican avisos ni correos (reglas-negocio §5.4).

También las fotos de la evolución (§4.2): `snapshot_runs.snapshot_for` único impide que dos ejecuciones escriban el
mismo día.

Dos capas: el cerrojo con nombre (`GET_LOCK`) deja pasar a una sola ejecución, y aun sin él (generación directa a la
vez) el único de `notifications.dedupe_key` y de `alert_runs.generated_for` impide duplicados.
"""

import threading
from datetime import date, timedelta

import pytest
from alembic import command
from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker

from app.cli import alerts as cli
from app.config import Settings, utcnow
from app.domain.condition import Status
from app.models import (
    Action,
    ActionSnapshot,
    AlertRun,
    AuditLog,
    Department,
    Notification,
    Plan,
    SnapshotRun,
    User,
    UserDepartment,
)
from app.services import alerts, progress_history

pytestmark = pytest.mark.mysql

TODAY = date(2026, 10, 12)  # lunes: también genera resúmenes
THREADS = 6


def _settings() -> Settings:
    return Settings(_env_file=None, secret_key="k" * 40)


@pytest.fixture
def factory(engine, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    factory = sessionmaker(engine, expire_on_commit=False)

    def _clean():
        with factory() as s:
            for model in (
                AuditLog,
                Notification,
                AlertRun,
                ActionSnapshot,
                SnapshotRun,
                Action,
                Plan,
                UserDepartment,
                User,
                Department,
            ):
                s.execute(delete(model))
            s.commit()

    _clean()
    with factory() as s:
        dept = Department(code="SSO", name="Departamento SSO", warn_days=15)
        s.add(dept)
        s.flush()
        users = [
            User(email=f"r{i}@example.com", full_name=f"Responsable {i}", password_hash="x", active=True)
            for i in range(4)
        ]
        coord = User(
            email="coord@example.com",
            full_name="Aprobación",
            global_role="coordinador_planta",
            password_hash="x",
            active=True,
        )
        s.add_all([*users, coord])
        s.flush()
        s.add_all(UserDepartment(user_id=u.id, department_id=dept.id, role="responsable") for u in users)
        plan = Plan(department_id=dept.id, title="Plan SSO", start_date=TODAY, status="activo")
        s.add(plan)
        s.flush()
        for i, u in enumerate(users):
            for j, days in enumerate((-2, 0, 2, 10)):
                due = TODAY + timedelta(days=days)
                s.add(
                    Action(
                        plan_id=plan.id,
                        seq=i * 10 + j + 1,
                        action_text="Acción",
                        responsible_id=u.id,
                        due_date=due,
                        original_due_date=due,
                        status=Status.PENDIENTE,
                    )
                )
        s.commit()
    yield factory
    _clean()


def _counts(factory) -> tuple[int, int, int]:
    with factory() as s:
        return (
            s.scalar(select(func.count(Notification.id))),
            s.scalar(select(func.count(func.distinct(Notification.dedupe_key)))),
            s.scalar(select(func.count(AlertRun.id)).where(AlertRun.generated_for == TODAY)),
        )


def test_concurrent_cli_runs_do_not_duplicate(factory, smtp):
    """Varias ejecuciones del comando a la vez: el cerrojo deja pasar a una; las otras no hacen nada."""
    barrier = threading.Barrier(THREADS)
    codes: list[int] = []

    def worker() -> None:
        barrier.wait()
        codes.append(
            cli.main(["--fecha", TODAY.isoformat(), "--ignorar-hora"], settings=_settings(), session_factory=factory)
        )

    threads = [threading.Thread(target=worker) for _ in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert codes == [0] * THREADS
    total, distinct, markers = _counts(factory)
    assert total == distinct and markers == 1
    assert total >= 16 + 1  # 4 avisos de plazo por responsable + resumen de planta del aprobador
    # Un correo por persona, nunca dos.
    assert len(smtp.messages) == len(set(smtp.to())) == 5

    # Una segunda tanda tampoco envía nada nuevo.
    assert (
        cli.main(["--fecha", TODAY.isoformat(), "--ignorar-hora"], settings=_settings(), session_factory=factory) == 0
    )
    assert _counts(factory)[0] == total and len(smtp.messages) == 5


def test_concurrent_generation_without_lock_does_not_duplicate(factory):
    """Sin el cerrojo (generación directa a la vez), los únicos impiden duplicados: confirma una sola."""
    barrier = threading.Barrier(THREADS)
    created: list[int] = []
    errors: list[Exception] = []

    def worker() -> None:
        with factory() as s:
            barrier.wait()
            try:
                n, _ = alerts.generate(s, today=TODAY, now=utcnow())
                created.append(n)
            except Exception as e:  # noqa: BLE001 — se reporta abajo
                errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    total, distinct, markers = _counts(factory)
    assert total == distinct and markers == 1
    assert sum(created) == total  # solo la ejecución que confirmó cuenta sus avisos (el resto: 0 o error)
    assert len(created) + len(errors) == THREADS  # un error (p. ej. interbloqueo de InnoDB) no deja nada escrito


def test_concurrent_snapshots_without_lock_write_each_day_once(factory):
    """Fotos tomadas a la vez sin el cerrojo: confirma una sola ejecución; las otras no dejan nada."""
    barrier = threading.Barrier(THREADS)
    rows: list[int] = []
    errors: list[Exception] = []

    def worker() -> None:
        with factory() as s:
            barrier.wait()
            try:
                rows.append(progress_history.take(s, today=TODAY, now=utcnow()).rows)
            except Exception as e:  # p. ej. un interbloqueo de InnoDB: esa ejecución no deja nada
                s.rollback()
                errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(rows) + len(errors) == THREADS
    assert sorted(rows) == [0] * (len(rows) - 1) + [16]
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(ActionSnapshot)) == 16
        assert s.scalar(select(func.count(SnapshotRun.id))) == 1
        assert s.scalar(select(func.count(AuditLog.id)).where(AuditLog.entity == "snapshot_run")) == 1

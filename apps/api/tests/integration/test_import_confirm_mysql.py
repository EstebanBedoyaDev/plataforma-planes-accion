"""Importador contra MySQL real: confirmación en una transacción, alias por departamento y lote bloqueado
(dos confirmaciones simultáneas del mismo lote: solo una crea el plan)."""

import threading
from datetime import date

import pytest
from alembic import command
from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker

from app.models import Action, AuditLog, Department, ImportBatch, Plan, ResponsibleAlias, User, UserDepartment
from app.services import imports
from app.services.errors import Conflict
from tests.excel_builders import historic_xlsx

pytestmark = pytest.mark.mysql

AS_OF = date(2026, 10, 11)
ROWS = [
    (1, "Taller ficticio de primeros auxilios", "Certificado", "Ana", "2026-10-01", "2026-10-05", None, "En Proceso"),
    (2, "Inspección de extintores", "Formato", "Ana", "2026-10-01", "2026-12-15", None, "Sin Empezar"),
]
MODELS = (AuditLog, Action, ImportBatch, Plan, ResponsibleAlias, UserDepartment, User, Department)


@pytest.fixture
def factory(engine, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    factory = sessionmaker(engine, expire_on_commit=False)

    def _clean():
        with factory() as s:
            s.execute(ImportBatch.__table__.update().values(plan_id=None))
            for model in MODELS:
                s.execute(delete(model))
            s.commit()

    _clean()
    yield factory
    _clean()


def _org(factory):
    with factory() as s:
        sso = Department(code="SSO", name="Departamento SSO", warn_days=15)
        coord = User(email="coord@example.com", full_name="Coordinación Ficticia", global_role="coordinador_planta")
        ana = User(email="ana@example.com", full_name="Ana Ficticia", global_role="usuario")
        s.add_all([sso, coord, ana])
        s.flush()
        s.add(UserDepartment(user_id=ana.id, department_id=sso.id, role="responsable"))
        s.commit()
        return sso.id, coord.id, ana.id


def test_confirm_on_mysql_and_concurrent_double_confirm(factory):
    sso_id, coord_id, ana_id = _org(factory)
    data = historic_xlsx(ROWS)
    with factory() as s:
        result = imports.preview(
            s, s.get(User, coord_id), data=data, file_name="sso.xlsx", department_id=sso_id, today=AS_OF
        )
        lote = result.batch.id
    assert result.preview.unresolved_responsibles == ["Ana"]

    outcomes: list[str] = []
    barrier = threading.Barrier(2)

    def worker():
        with factory() as s:
            barrier.wait()
            try:
                imports.confirm(
                    s,
                    s.get(User, coord_id),
                    lote,
                    data=data,
                    decisions=imports.Decisions(
                        title="Plan SSO", responsibles={"Ana": ana_id}, end_date=date(2027, 1, 22)
                    ),
                    today=AS_OF,
                )
                outcomes.append("ok")
            except Conflict:
                s.rollback()
                outcomes.append("409")

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(outcomes) == ["409", "ok"]
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Plan)) == 1
        assert s.scalar(select(func.count()).select_from(Action)) == 2
        (alias,) = s.scalars(select(ResponsibleAlias)).all()
        assert (alias.department_id, alias.alias_normalized, alias.user_id) == (sso_id, "ana", ana_id)
        assert s.get(ImportBatch, lote).status == "confirmado"

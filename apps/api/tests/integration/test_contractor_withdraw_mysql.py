"""Quitar un archivo mientras otra persona sube otro al mismo envío (MySQL real, reglas-negocio §11.5, fase 11).

`withdraw_file` toma el cerrojo del contratista como **primera** lectura tras el `rollback`: en REPEATABLE READ, el
conteo de archivos que decide si el envío queda retirado ve lo que la subida confirmó mientras se esperaba. Nunca un
envío retirado con un archivo colgado.
"""

import threading
import time
from io import BytesIO

import pytest
from alembic import command
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app.cli import fake_files
from app.domain import contractor_questionnaire as q
from app.models import (
    AuditLog,
    Contractor,
    ContractorCategory,
    ContractorFile,
    ContractorSubmission,
    Notification,
    User,
)
from app.services import contractor_answers
from app.services import contractors as contractors_service

pytestmark = pytest.mark.mysql

KEY = "legal.rtu"


@pytest.fixture
def factory(engine, alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    factory = sessionmaker(engine, expire_on_commit=False)

    def _clean():
        with factory() as s:
            for model in (
                Notification,
                AuditLog,
                ContractorFile,
                ContractorSubmission,
                ContractorCategory,
                Contractor,
                User,
            ):
                s.execute(delete(model))
            s.commit()

    _clean()
    yield factory
    _clean()


def _setup(factory) -> tuple[int, int, int]:
    """Contratista con un envío «Sí» por revisar y un archivo; devuelve (gestora, contratista, archivo)."""
    with factory() as s:
        u = User(email="gestora.carrera@example.com", full_name="Gestora Ficticia", global_role="usuario")
        u.contractor_manager = True
        s.add(u)
        s.flush()
        c = Contractor(
            name="Contratista Ficticio",
            name_key="contratista ficticio",
            active=True,
            template_code=q.TEMPLATE.code,
            template_version=q.TEMPLATE.version,
            workers_assigned=5,
            activity_scope="servicio_general",
        )
        s.add(c)
        s.commit()
        uid, cid = u.id, c.id
    with factory() as s:
        contractor_answers.upload_file(s, s.get(User, uid), cid, KEY, BytesIO(fake_files.pdf("uno")), "uno.pdf")
        fid = s.scalar(select(ContractorFile.id))
    return uid, cid, fid


def test_withdrawing_the_last_file_sees_a_file_uploaded_while_waiting(factory, storage_dir):
    uid, cid, fid = _setup(factory)
    errors: list[Exception] = []

    with factory() as other:
        # Otra sesión toma el cerrojo del contratista y suma un archivo al mismo envío, sin confirmar todavía.
        contractors_service.lock(other, other.get(Contractor, cid))
        sub = other.scalar(select(ContractorSubmission).where(ContractorSubmission.status == q.Review.POR_REVISAR))
        other.add(
            ContractorFile(
                submission_id=sub.id,
                file_name="dos.pdf",
                storage_key="clave-ficticia-dos",
                mime_type="application/pdf",
                size_bytes=10,
                sha256="0" * 64,
                uploaded_by=uid,
                uploaded_at=sub.submitted_at,
            )
        )
        other.flush()

        def withdraw() -> None:
            with factory() as s:
                try:
                    contractor_answers.withdraw_file(s, s.get(User, uid), fid)
                except Exception as e:  # noqa: BLE001 — se comprueba abajo
                    errors.append(e)

        t = threading.Thread(target=withdraw)
        t.start()
        time.sleep(0.5)
        assert t.is_alive(), "quitar no esperó el cerrojo del contratista"
        other.commit()
        t.join(timeout=30)

    assert errors == []
    with factory() as s:
        sub = s.scalar(select(ContractorSubmission))
        files = s.scalars(select(ContractorFile.file_name)).all()
    assert files == ["dos.pdf"]
    assert sub.status == q.Review.POR_REVISAR  # no quedó retirado con un archivo colgado

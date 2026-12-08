"""make seed: datos ficticios de desarrollo, por los servicios (audit_log), idempotente y nunca en producción."""

from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import storage
from app.cli import seed
from app.config import get_settings
from app.domain.condition import DEFAULT_WARN_DAYS, ActionDates, Condition, Status, compute_condition
from app.models import (
    Action,
    AuditLog,
    Contractor,
    ContractorFile,
    ContractorSubmission,
    Department,
    Evidence,
    Notification,
    Plan,
    User,
    UserDepartment,
)
from app.security import verify_password

AS_OF = date(2026, 10, 11)
PASSWORD = "contraseña-de-prueba-seed"


def _factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    from app.models import Base

    Base.metadata.create_all(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def session_factory():
    engine, factory = _factory()
    yield factory
    engine.dispose()


@pytest.fixture(scope="module")
def seed_storage(tmp_path_factory):
    return tmp_path_factory.mktemp("seed") / "storage"


def _seed_once(seed_storage, *, evidences: bool):
    mp = pytest.MonkeyPatch()
    mp.setenv("SEED_PASSWORD", PASSWORD)
    mp.setattr(storage, "configured_dir", lambda: seed_storage)
    mp.setattr(get_settings(), "evidencias_habilitadas", evidences)
    engine, factory = _factory()
    code = seed.main(factory, today=AS_OF)
    return mp, engine, code, factory


@pytest.fixture(scope="module")
def seeded(seed_storage):
    """Una sola corrida para las comprobaciones de datos (argon2 por usuario es lento), con las evidencias apagadas
    (valor por defecto, decisión del cliente 2026-11-28)."""
    mp, engine, code, factory = _seed_once(seed_storage, evidences=False)
    yield code, factory
    mp.undo()
    engine.dispose()


@pytest.fixture(scope="module")
def seeded_with_evidences(tmp_path_factory):
    """Con `EVIDENCIAS_HABILITADAS=true` (flujo anterior): evidencias ficticias en su propio storage."""
    path = tmp_path_factory.mktemp("seed-evidencias") / "storage"
    mp, engine, code, factory = _seed_once(path, evidences=True)
    mp.undo()  # solo para sembrar: las comprobaciones leen la BD
    yield code, factory, path
    engine.dispose()


def _counts(db) -> dict[str, int]:
    return {m.__name__: db.scalar(select(func.count()).select_from(m)) for m in (User, Department, Plan, Action)}


# ---------- guardas ----------


def test_refuses_in_production(monkeypatch, capsys, session_factory):
    monkeypatch.setenv("SEED_PASSWORD", PASSWORD)
    monkeypatch.setattr(seed, "get_settings", lambda: SimpleNamespace(env="production"))
    assert seed.main(session_factory, today=AS_OF) == 1
    assert "producción" in capsys.readouterr().err
    with session_factory() as db:
        assert _counts(db)["User"] == 0


def test_requires_password(monkeypatch, capsys, session_factory):
    monkeypatch.delenv("SEED_PASSWORD", raising=False)
    assert seed.main(session_factory, today=AS_OF) == 1
    assert "SEED_PASSWORD" in capsys.readouterr().err
    with session_factory() as db:
        assert _counts(db)["User"] == 0


def test_rejects_short_password(monkeypatch, capsys, session_factory):
    monkeypatch.setenv("SEED_PASSWORD", "corta")
    assert seed.main(session_factory, today=AS_OF) == 1
    err = capsys.readouterr().err
    assert "12 caracteres" in err and "corta" not in err


def test_existing_department_code_aborts_without_writing(monkeypatch, capsys, session_factory):
    monkeypatch.setenv("SEED_PASSWORD", PASSWORD)
    with session_factory() as db:
        db.add(Department(code="RH", name="Recursos Humanos"))
        db.commit()
    assert seed.main(session_factory, today=AS_OF) == 0
    assert "Ya existen datos de prueba" in capsys.readouterr().out
    with session_factory() as db:
        assert _counts(db) == {"User": 0, "Department": 1, "Plan": 0, "Action": 0}


# ---------- datos creados ----------


def test_seed_succeeds(seeded):
    code, _ = seeded
    assert code == 0


def test_departments(seeded):
    _, factory = seeded
    with factory() as db:
        assert sorted(d.code for d in db.scalars(select(Department))) == ["CAL", "CONTR", "INF", "RH", "SSO"]
        contr = db.scalars(select(Department).where(Department.code == "CONTR")).one()
        assert contr.kind == "contratistas"  # compromisos de contratistas (§11.9), creado al elegir la gestora
        (plan,) = db.scalars(select(Plan).where(Plan.department_id == contr.id)).all()
        assert [a.category for a in plan.actions] == ["SSO"]  # el «No» aceptado del seed


def test_users_roles_and_passwords(seeded):
    _, factory = seeded
    with factory() as db:
        users = list(db.scalars(select(User)))
        assert all(u.email.endswith("@example.com") for u in users)
        by_role = {}
        for u in users:
            by_role.setdefault(u.global_role, []).append(u)
        assert len(by_role["admin"]) == 1
        assert len(by_role["coordinador_planta"]) == 2
        assert len(by_role["gerencia"]) == 1
        pending = [u for u in users if u.password_hash is None]
        assert len(pending) == 1 and pending[0].active
        others = [u for u in users if u.password_hash is not None]
        assert all(verify_password(PASSWORD, u.password_hash) for u in others)

        for dept in db.scalars(select(Department).where(Department.kind != "contratistas")):
            roles = [m.role for m in db.scalars(select(UserDepartment).where(UserDepartment.department_id == dept.id))]
            assert roles.count("jefe") == 1, dept.code
            assert roles.count("responsable") >= 2, dept.code


def test_active_consulta_user_for_e2e(seeded):
    """Fase 9: un usuario de consulta activo (las pruebas e2e entran con los seis roles)."""
    _, factory = seeded
    with factory() as db:
        user = db.scalar(select(User).where(User.email == seed.CONSULTA[0]))
        assert user is not None and user.active and verify_password(PASSWORD, user.password_hash)
        assert [(m.department.code, m.role) for m in user.memberships] == [("RH", "consulta")]


def test_contractor_users_and_contractors(seeded):
    """Fase 10: gestora y revisores por tema (marcas puestas por el Aprobador) y contratistas ficticios."""
    _, factory = seeded
    with factory() as db:
        gestora = db.scalar(select(User).where(User.email == "gestora.contratistas@example.com"))
        assert gestora.contractor_manager and not gestora.contractor_reviewer
        sso = db.scalar(select(User).where(User.email == "revisor.sso@example.com"))
        assert sso.contractor_reviewer and sorted(t.topic for t in sso.reviewer_topics) == ["laboral", "sso"]
        rows = db.scalars(select(Contractor)).all()
        assert len(rows) == len(seed.CONTRACTORS)
        assert all(c.created_by == gestora.id and c.template_version == "4.0" for c in rows)
        assert all(c.email is None or c.email.endswith("@example.com") for c in rows)


def test_actions_cover_every_status_and_one_overdue(seeded):
    _, factory = seeded
    with factory() as db:
        actions = list(db.scalars(select(Action)))
        assert {a.status for a in actions} == set(Status) - {Status.EN_REVISION}  # sin evidencias, no hay revisión
        assert any(a.status in (Status.PENDIENTE, Status.EN_PROGRESO) and a.due_date < AS_OF for a in actions)
        assert all(p.status == "activo" for p in db.scalars(select(Plan)))


def _conditions(db) -> dict[int, Condition]:
    return {
        a.id: compute_condition(
            ActionDates(Status(a.status), a.start_date, a.due_date, a.completed_at, a.submitted_at),
            AS_OF,
            a.plan.department.warn_days,
        )
        for a in db.scalars(select(Action))
    }


def test_gantt_and_calendar_cases(seeded):
    """Fase 6: lo que el cronograma y el calendario deben poder mostrar con datos del seed."""
    _, factory = seeded
    with factory() as db:
        actions = list(db.scalars(select(Action)))
        assert any(a.start_date is None for a in actions)  # hito
        conditions = set(_conditions(db).values())
        assert {
            Condition.CUMPLIDA,
            Condition.CUMPLIDA_TARDE,
            Condition.CANCELADA,
            Condition.VENCIDA,
            Condition.POR_VENCER,
            Condition.AL_DIA,
        } <= conditions
        late = [a for a in actions if a.status == Status.COMPLETADA and a.completed_at > a.due_date]
        assert late


def test_one_action_is_rescheduled_with_a_reason(seeded):
    _, factory = seeded
    with factory() as db:
        moved = [a for a in db.scalars(select(Action)) if a.original_due_date != a.due_date]
        assert len(moved) == 1
        (a,) = moved
        assert a.due_date > a.original_due_date
        (log,) = db.scalars(
            select(AuditLog).where(AuditLog.entity == "action", AuditLog.entity_id == a.id, AuditLog.event == "update")
        )
        assert log.diff["due_date"] == [a.original_due_date.isoformat(), a.due_date.isoformat()]
        assert log.diff["motivo"]


def test_departments_use_default_warn_days_and_show_each_open_condition(seeded):
    """Departamentos nuevos con 15 días de aviso; cada uno con alguna acción "por vencer" (reglas-negocio §3)."""
    _, factory = seeded
    with factory() as db:
        for dept in db.scalars(select(Department).where(Department.kind != "contratistas")):
            assert dept.warn_days == DEFAULT_WARN_DAYS == 15
            conditions = {
                compute_condition(
                    ActionDates(Status(a.status), a.start_date, a.due_date, a.completed_at, a.submitted_at),
                    AS_OF,
                    dept.warn_days,
                )
                for a in db.scalars(select(Action).join(Plan).where(Plan.department_id == dept.id))
            }
            assert {Condition.POR_VENCER, Condition.AL_DIA} <= conditions, dept.code
        sso = db.scalars(select(Department).where(Department.code == "SSO")).one()
        sso_actions = db.scalars(select(Action).join(Plan).where(Plan.department_id == sso.id)).all()
        assert any(a.due_date < AS_OF and a.status == Status.EN_PROGRESO for a in sso_actions)  # una vencida


def test_completed_are_marked_done_by_an_approver_without_evidence(seeded):
    _, factory = seeded
    with factory() as db:
        assert db.scalars(select(Evidence)).first() is None
        done = db.scalars(select(Action).where(Action.status == Status.COMPLETADA)).all()
        assert done
        for a in done:
            assert a.completed_at == AS_OF and a.progress_pct == 100
            assert a.completion_note == seed.SEED_NOTE


def test_with_evidences_review_and_completed_have_fake_evidence(seeded_with_evidences):
    code, factory, _ = seeded_with_evidences
    assert code == 0
    with factory() as db:
        assert {a.status for a in db.scalars(select(Action))} == set(Status)
        in_review = db.scalars(select(Action).where(Action.status == Status.EN_REVISION)).all()
        assert in_review
        for a in in_review:
            [ev] = db.scalars(select(Evidence).where(Evidence.action_id == a.id)).all()
            assert ev.review_status == "pendiente" and ev.uploaded_by == a.responsible_id
            assert a.submitted_at == AS_OF
        done = db.scalars(select(Action).where(Action.status == Status.COMPLETADA)).all()
        assert done
        for a in done:
            [ev] = db.scalars(select(Evidence).where(Evidence.action_id == a.id)).all()
            assert ev.review_status == "aprobada"
            assert ev.reviewed_by not in (None, a.responsible_id, ev.uploaded_by)
            assert a.completed_at == AS_OF
        evidence_logs = list(
            db.scalars(select(AuditLog).where(AuditLog.entity == "evidence", AuditLog.event == "create"))
        )
        assert evidence_logs
        assert all("ficticia" not in str(log.diff) for log in evidence_logs)  # sin nombre de archivo


def test_fake_evidence_files_go_through_the_storage(seeded_with_evidences):
    _, factory, seed_storage = seeded_with_evidences
    with factory() as db:
        rows = [*db.scalars(select(Evidence)).all(), *db.scalars(select(ContractorFile)).all()]
    assert rows
    assert {ev.mime_type for ev in rows} <= {"application/pdf", "image/png"}
    assert sorted(p.name for p in seed_storage.iterdir() if p.is_file()) == sorted(ev.storage_key for ev in rows)
    for ev in rows:
        assert (seed_storage / ev.storage_key).stat().st_size == ev.size_bytes > 0


def test_seeded_questionnaire_has_every_state(seeded_with_evidences):
    _, factory, _ = seeded_with_evidences
    with factory() as db:
        rows = db.scalars(select(ContractorSubmission).order_by(ContractorSubmission.id)).all()
        states = {(s.requirement_key, s.answer, s.status) for s in rows}
        assert states == {
            ("legal.escritura", "si", "aceptado"),
            ("legal.rtu", "si", "por_revisar"),
            ("sso.epp", "si", "por_revisar"),
            ("sso.matriz_peligros", "no", "aceptado"),
            ("ambiental.licencia", "na", "por_revisar"),
        }
        assert all(s.reviewed_by not in (None, s.submitted_by) for s in rows if s.status == "aceptado")


def test_an_action_belongs_to_a_plant_coordinator(seeded):
    _, factory = seeded
    with factory() as db:
        coord_ids = set(db.scalars(select(User.id).where(User.global_role == "coordinador_planta")))
        assert any(a.responsible_id in coord_ids for a in db.scalars(select(Action)))


def test_everything_is_audited(seeded):
    _, factory = seeded
    with factory() as db:
        logs = list(db.scalars(select(AuditLog)))
        created = {(log.entity, log.entity_id) for log in logs if log.event == "create"}
        for model, entity in ((User, "user"), (Department, "department"), (Plan, "plan"), (Action, "action")):
            for obj_id in db.scalars(select(model.id)):
                assert (entity, obj_id) in created, (entity, obj_id)
        for ev_id in db.scalars(select(Evidence.id)):
            assert ("evidence", ev_id) in created
        transitions = [log for log in logs if log.entity == "action" and log.event == "transition"]
        assert transitions
        assert PASSWORD not in str([log.diff for log in logs])


def test_only_event_notices_from_the_services(seeded):
    """El seed no inserta avisos a mano: los de eventos salen de los servicios (como en la realidad) y los de
    plazos y resúmenes los crea el job (`make alerts`)."""
    _, factory = seeded
    with factory() as db:
        kinds = set(db.scalars(select(Notification.kind)))
        assert kinds  # p. ej. asignada, por_revisar, aprobada
        assert kinds <= {"asignada", "asignadas_plan", "fecha_cambiada", "por_revisar", "rechazada", "aprobada"}
        assert all(n.email_status == "pendiente" and n.for_date is None for n in db.scalars(select(Notification)))


def test_password_never_printed(monkeypatch, capsys, session_factory):
    monkeypatch.setenv("SEED_PASSWORD", PASSWORD)
    assert seed.main(session_factory, today=AS_OF) == 0
    out = capsys.readouterr()
    assert PASSWORD not in out.out + out.err
    assert "admin@example.com" in out.out


def test_second_run_does_not_duplicate(seeded, capsys):
    _, factory = seeded
    with factory() as db:
        before = _counts(db)
    assert seed.main(factory, today=AS_OF) == 0
    assert "Ya existen datos de prueba" in capsys.readouterr().out
    with factory() as db:
        assert _counts(db) == before


def test_failure_does_not_print_exception_text(monkeypatch, capsys, session_factory):
    """Un error de BD trae los parámetros de la sentencia (hashes): solo se imprime el tipo."""
    monkeypatch.setenv("SEED_PASSWORD", PASSWORD)

    def boom(*_a, **_k):
        raise RuntimeError("[parameters: ('$argon2id$v=19$hash-secreto',)]")

    monkeypatch.setattr(seed.departments, "create", boom)
    assert seed.main(session_factory, today=AS_OF) == 1
    out = capsys.readouterr()
    assert "RuntimeError" in out.err
    assert "argon2" not in out.out + out.err and PASSWORD not in out.out + out.err


def test_service_error_message_is_shown(monkeypatch, capsys, session_factory):
    from app.services.errors import Invalid

    monkeypatch.setenv("SEED_PASSWORD", PASSWORD)

    def invalid(*_a, **_k):
        raise Invalid("El nombre es obligatorio")

    monkeypatch.setattr(seed.departments, "create", invalid)
    assert seed.main(session_factory, today=AS_OF) == 1
    assert "El nombre es obligatorio" in capsys.readouterr().err


# ---------- fase 8: fecha de finalización y plan estilo Infraestructura ----------


def test_every_plan_has_end_date(seeded):
    _, factory = seeded
    with factory() as db:
        assert all(p.end_date is not None and p.end_date > AS_OF for p in db.scalars(select(Plan)))


def test_infra_like_plan_has_grouping_fields_for_the_charts(seeded):
    _, factory = seeded
    with factory() as db:
        inf = db.scalars(select(Department).where(Department.code == "INF")).one()
        (plan,) = db.scalars(select(Plan).where(Plan.department_id == inf.id)).all()
        acts = plan.actions
        assert len(acts) == 40
        assert all(a.district and a.farm and a.category for a in acts)
        assert {a.area for a in acts} == set(seed.INFRA_AREAS) and len(seed.INFRA_AREAS) == 2  # filtro "Área" (8b)
        # en el resto de la planta nadie usa áreas (los gráficos y el filtro solo salen donde hay datos), salvo el
        # compromiso de contratistas, que lleva las categorías del contratista (§11.9)
        with_area = select(func.count()).select_from(Action).join(Plan).join(Department)
        assert db.scalar(with_area.where(Action.area.is_not(None), Department.kind != "contratistas")) == 40
        assert {a.priority for a in acts} == {"alta", "media", "baja"}
        assert len({a.category for a in acts}) >= 4 and len({a.district for a in acts}) >= 3
        assert {Status.PENDIENTE, Status.EN_PROGRESO, Status.COMPLETADA} <= {a.status for a in acts}
        assert any(a.due_date < AS_OF and a.status != Status.COMPLETADA for a in acts)  # alguna vencida
        assert any(a.due_date > plan.end_date for a in acts)  # una pasa del fin del plan (advertencia)
        # el jefe se asignó una a sí mismo (regla del 2026-11-24)
        jefe = db.scalars(select(User).where(User.email == "jefe.inf@example.com")).one()
        assert any(a.responsible_id == jefe.id for a in acts)
        assert all("@example.com" in u.email for u in db.scalars(select(User)))

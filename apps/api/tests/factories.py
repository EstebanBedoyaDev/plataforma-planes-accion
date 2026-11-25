"""Datos ficticios mínimos para tests con BD (correos solo en dominios reservados)."""

from datetime import date
from itertools import count
from uuid import uuid4

from sqlalchemy.orm import Session

from app.domain.condition import Status
from app.models import Action, Department, Evidence, Plan, User, UserDepartment

_seq = count(1)
AS_OF = date(2026, 10, 11)


def dept(db: Session, code: str, *, active: bool = True) -> Department:
    d = Department(code=code, name=f"Departamento {code}", active=active)
    db.add(d)
    db.commit()
    return d


def user(
    db: Session,
    global_role: str = "usuario",
    memberships: dict[Department, str] | None = None,
    *,
    active: bool = True,
    name: str | None = None,
) -> User:
    n = next(_seq)
    u = User(
        email=f"persona{n}@example.com",
        full_name=name or f"Persona {n}",
        global_role=global_role,
        active=active,
        password_hash="x",  # nunca se usa para login en estos tests
    )
    db.add(u)
    db.flush()
    for d, role in (memberships or {}).items():
        db.add(UserDepartment(user_id=u.id, department_id=d.id, role=role))
    db.commit()
    db.refresh(u)
    return u


def plan(db: Session, department: Department, *, status: str = "activo", end_date: date | None = None) -> Plan:
    """`end_date` None = plan anterior a la fase 8 (sin fecha de finalización)."""
    p = Plan(
        department_id=department.id, title=f"Plan {department.code}", start_date=AS_OF, end_date=end_date, status=status
    )
    db.add(p)
    db.commit()
    return p


def action(
    db: Session,
    department: Department,
    responsible: User | None,
    status: Status = Status.PENDIENTE,
    *,
    plan: Plan | None = None,
) -> Action:
    if plan is None:
        plan = Plan(department_id=department.id, title=f"Plan {department.code}", start_date=AS_OF)
        db.add(plan)
        db.flush()
    a = Action(
        plan_id=plan.id,
        seq=next(_seq),
        action_text="Actualizar el procedimiento",
        responsible_id=responsible.id if responsible else None,
        due_date=AS_OF,
        original_due_date=AS_OF,
        status=status,
    )
    db.add(a)
    db.commit()
    return a


def evidence(db: Session, action: Action, uploaded_by: User, *, review_status: str = "pendiente") -> Evidence:
    """Solo la fila, sin archivo en disco (como las evidencias de antes de la fase 5). Para un archivo real: el
    servicio `app.services.evidences.upload`."""
    e = Evidence(
        action_id=action.id,
        file_name="evidencia.pdf",
        storage_key=str(uuid4()),
        mime_type="application/pdf",
        size_bytes=1024,
        sha256="0" * 64,
        uploaded_by=uploaded_by.id,
        review_status=review_status,
    )
    db.add(e)
    db.commit()
    return e

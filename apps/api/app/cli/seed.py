"""Datos ficticios para desarrollo y demos: `make seed` (python -m app.cli.seed).

- Se niega a correr con ENV=production.
- La contraseña de todos los usuarios activos sale de la variable SEED_PASSWORD (obligatoria, mín. 12); nunca
  se imprime ni va a audit_log. Uso sin dejarla en el historial del shell:
  `read -rs SEED_PASSWORD && export SEED_PASSWORD && make seed; unset SEED_PASSWORD`
- Todo pasa por los servicios (quedan en audit_log). Con las evidencias apagadas (por defecto, decisión del cliente
  2026-11-28) el aprobador marca cumplidas las completadas (con nota) y las "en revisión" quedan en progreso con
  avance; con `EVIDENCIAS_HABILITADAS=true`, archivos ficticios pequeños generados en código (PDF o PNG,
  app/cli/fake_files.py) que el servicio de evidencias guarda en STORAGE_DIR.
- Idempotente: si ya existe alguno de sus correos o códigos de departamento, avisa y no escribe nada.
- `today` = hoy en la planta (`plant_today()`); los plazos se calculan respecto a él.
"""

import os
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from io import BytesIO

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.cli import fake_files
from app.config import evidences_enabled, get_settings, plant_today
from app.domain.condition import Status
from app.domain.contractor_questionnaire import TEMPLATE, Answer
from app.domain.contractors import Topic
from app.models import Action, Department, User
from app.security import MIN_PASSWORD_LEN
from app.services import (
    actions,
    contractor_answers,
    contractor_commitments,
    contractor_reviewers,
    contractors,
    departments,
    evidences,
    invitations,
    plans,
    users,
)
from app.services.auth import create_user as create_console_user
from app.services.errors import ServiceError

DEPARTMENTS = (
    ("RH", "Recursos Humanos"),
    ("SSO", "Seguridad y Salud Ocupacional"),
    ("CAL", "Calidad"),
    ("INF", "Infraestructura (prueba)"),
)
ADMIN = ("admin@example.com", "Administración (prueba)")
GLOBAL_USERS = (
    ("coordinacion.titular@example.com", "Coordinación titular (prueba)", "coordinador_planta"),
    ("coordinacion.suplente@example.com", "Coordinación suplente (prueba)", "coordinador_planta"),
    ("gerencia@example.com", "Gerencia (prueba)", "gerencia"),
)
PENDING = ("pendiente.cal@example.com", "Consulta Calidad (invitación pendiente)", "CAL", "consulta")
# Consulta activa (fase 9): las pruebas e2e entran con cada rol.
CONSULTA = ("consulta.rh@example.com", "Consulta RH (prueba)", "RH", "consulta")
# Contratistas (fase 10, reglas-negocio §11): gestora y revisores por tema (marcas de Usuarios).
CONTRACTOR_USERS = (
    ("gestora.contratistas@example.com", "Gestora de contratistas (prueba)", True, ()),
    ("revisor.legal@example.com", "Revisión Legal (prueba)", False, (Topic.LEGAL,)),
    ("revisor.sso@example.com", "Revisión SSO y Laboral (prueba)", False, (Topic.SSO, Topic.LABORAL)),
)
# Empresa, categorías, contacto, teléfono, correo (ficticios).
CONTRACTORS = (
    ("Transportes Ficticios Norte (prueba)", ["transporte_fruta"], "Contacto Norte", "5555-0101", "norte@example.com"),
    ("Fletes de Aceite Ficticios (prueba)", ["transporte_aceite"], "Contacto Fletes", "5555-0102", None),
    ("Buses Ficticios del Sur (prueba)", ["transporte_personal"], "Contacto Sur", "5555-0103", "sur@example.com"),
    ("Maquinaria y Riego Ficticios (prueba)", ["maquinaria", "riego"], "Contacto Maquinaria", "5555-0104", None),
    ("Comedor Finca Ficticia (prueba)", ["comedores"], "Contacto Comedor", None, None),
    ("Seguridad Ficticia (prueba)", ["seguridad"], "Contacto Seguridad", "5555-0106", "seguridad@example.com"),
)


def _dept_users(code: str) -> list[tuple[str, str, str]]:
    low = code.lower()
    return [
        (f"jefe.{low}@example.com", f"Jefatura {code} (prueba)", "jefe"),
        (f"responsable1.{low}@example.com", f"Responsable 1 {code} (prueba)", "responsable"),
        (f"responsable2.{low}@example.com", f"Responsable 2 {code} (prueba)", "responsable"),
    ]


def seed_emails() -> list[str]:
    emails = [ADMIN[0], *(u[0] for u in GLOBAL_USERS), CONSULTA[0], *(u[0] for u in CONTRACTOR_USERS), PENDING[0]]
    for code, _ in DEPARTMENTS:
        emails += [u[0] for u in _dept_users(code)]
    return emails


@dataclass(frozen=True)
class Spec:
    finding: str
    action_text: str
    expected_evidence: str
    due_in_days: int  # respecto a hoy; negativo = vencida
    responsible: str  # "r1", "r2" o "suplente"
    status: Status
    with_start: bool = True  # False: sin fecha de inicio (hito en el cronograma)
    reschedule_days: int = 0  # > 0: el aprobador mueve la fecha límite estos días, con motivo


SPECS: dict[str, list[Spec]] = {
    "RH": [
        Spec(
            "Inducción de personal nuevo sin registro de asistencia",
            "Implementar registro firmado de asistencia a la inducción",
            "Formato de asistencia firmado",
            30,
            "r1",
            Status.PENDIENTE,
        ),
        Spec(
            "Política de no discriminación no publicada en planta",
            "Publicar la política en carteleras y comedor",
            "Fotografías de las carteleras",
            3,
            "r2",
            Status.EN_PROGRESO,
        ),
        Spec(
            "Contratos de trabajadores temporales sin copia entregada",
            "Entregar copia del contrato a cada trabajador temporal",
            "Acuse de recibo firmado",
            -10,
            "r1",
            Status.PENDIENTE,
        ),
        Spec(
            "Reglamento interno sin difundir al personal de turno",
            "Difundir el reglamento interno en los tres turnos",
            "Listas de asistencia de los tres turnos",
            8,
            "r1",
            Status.EN_PROGRESO,
            reschedule_days=21,
        ),
        Spec(
            "Procedimiento de quejas sin actualizar",
            "Actualizar el procedimiento de quejas y socializarlo",
            "Procedimiento versionado y lista de socialización",
            20,
            "r2",
            Status.EN_REVISION,
        ),
        Spec(
            "Comité de trabajadores sin acta de conformación",
            "Levantar el acta de conformación del comité",
            "Acta firmada",
            10,
            "r1",
            Status.COMPLETADA,
        ),
        Spec(
            "Capacitación duplicada en el plan anual",
            "Unificar las capacitaciones repetidas",
            "Plan anual corregido",
            40,
            "r2",
            Status.CANCELADA,
        ),
    ],
    "SSO": [
        Spec(
            "Extintores con inspección mensual vencida",
            "Realizar y registrar la inspección mensual de extintores",
            "Registro de inspección",
            -5,
            "r1",
            Status.EN_PROGRESO,
        ),
        Spec(
            "Matriz de riesgos sin el área de calderas",
            "Incluir el área de calderas en la matriz de riesgos",
            "Matriz de riesgos actualizada",
            15,
            "r2",
            Status.EN_REVISION,
        ),
        Spec(
            "Botiquines de planta sin reposición registrada",
            "Reponer los botiquines y registrar la reposición",
            "Registro de reposición firmado",
            10,
            "r1",
            Status.EN_PROGRESO,
        ),
        Spec(
            "Simulacro de evacuación sin informe",
            "Elaborar el informe del último simulacro",
            "Informe del simulacro",
            25,
            "suplente",
            Status.PENDIENTE,
        ),
        Spec(
            "Hojas de seguridad de químicos sin actualizar",
            "Actualizar las hojas de seguridad del almacén de químicos",
            "Hojas de seguridad vigentes",
            20,
            "r2",
            Status.PENDIENTE,
            with_start=False,
        ),
        Spec(
            "Capacitación en uso de extintores sin registro",
            "Capacitar a las brigadas en el uso de extintores",
            "Registro de capacitación firmado",
            -4,
            "r1",
            Status.COMPLETADA,  # se aprueba hoy, después del límite: cumplida tarde
        ),
        Spec(
            "Señalización de rutas de evacuación incompleta",
            "Completar la señalización en bodegas",
            "Fotografías de la señalización",
            5,
            "r2",
            Status.COMPLETADA,
        ),
    ],
    "CAL": [
        Spec(
            "Balanza de recepción sin certificado de calibración",
            "Calibrar la balanza con un laboratorio acreditado",
            "Certificado de calibración",
            45,
            "r1",
            Status.PENDIENTE,
        ),
        Spec(
            "Registros de trazabilidad de fruta incompletos",
            "Completar los registros de origen de la fruta del mes",
            "Registros completos",
            12,
            "r2",
            Status.EN_PROGRESO,
        ),
        Spec(
            "Muestreo de aceite duplicado",
            "Eliminar el muestreo duplicado del turno nocturno",
            "Procedimiento de muestreo corregido",
            30,
            "r1",
            Status.CANCELADA,
        ),
    ],
}

PLAN_START_DAYS_AGO = 60
PLAN_END_IN_DAYS = 120  # fecha de finalización de los planes ficticios (fase 8)

# Plan estilo Infraestructura (fase 8), para que los tableros tengan datos: todo inventado.
INFRA_ACTIONS = 39  # más la del jefe: 40
INFRA_PLACES = (
    ("Distrito Ficticio Norte", ("Finca Ficticia A", "Finca Ficticia B")),
    ("Distrito Ficticio Sur", ("Finca Ficticia C", "Finca Ficticia D")),
    ("Distrito Ficticio Centro", ("Finca Ficticia E", "Finca Ficticia F")),
)
INFRA_CATEGORIES = ("Techos", "Letrinas", "Comedores", "Bodegas", "Caminos")
INFRA_PRIORITIES = ("alta", "media", "baja")
INFRA_AREAS = ("Obra civil (prueba)", "Mantenimiento (prueba)")  # fase 8b: filtro "Área" del tablero


INFRA_KIND = "infraestructura"
SEED_NOTE = "Confirmado por correo (dato de prueba)"


def _fake_evidence(db: Session, action: Action, uploader: User) -> None:
    """Sube una evidencia ficticia (PDF o PNG generado en código) con el servicio real: storage + audit_log."""
    if action.seq % 2:
        data, name = fake_files.pdf(f"Evidencia ficticia - accion {action.seq}"), f"evidencia-ficticia-{action.seq}.pdf"
    else:
        data, name = fake_files.png(rgb=(40, 120, (action.seq * 37) % 256)), f"foto-ficticia-{action.seq}.png"
    evidences.upload(db, uploader, action.id, BytesIO(data), name)


def _drive(db: Session, action: Action, target: Status, *, responsible: User, coordinator: User, today: date) -> None:
    """Lleva la acción (recién creada, pendiente) a `target` con las transiciones reales."""

    def move(actor: User, to: Status, comment: str | None = None) -> None:
        actions.transition(db, actor, action.id, to, comment=comment, today=today)

    if target == Status.PENDIENTE:
        return
    if target == Status.CANCELADA:
        move(coordinator, Status.CANCELADA, "Ya no aplica (dato de prueba)")
        return
    move(responsible, Status.EN_PROGRESO)
    if target == Status.EN_PROGRESO:
        return
    if not evidences_enabled():  # sin evidencias no hay "en revisión": queda en progreso, con avance
        if target == Status.EN_REVISION:
            actions.update_progress(db, responsible, action.id, 80)
        else:
            actions.transition(db, coordinator, action.id, Status.COMPLETADA, comment=None, today=today, note=SEED_NOTE)
        return
    _fake_evidence(db, action, responsible)
    move(responsible, Status.EN_REVISION)
    if target == Status.COMPLETADA:
        move(coordinator, Status.COMPLETADA)


def _existing(db: Session) -> list[str]:
    found = list(db.scalars(select(User.email).where(User.email.in_(seed_emails()))))
    found += list(db.scalars(select(Department.code).where(Department.code.in_([c for c, _ in DEPARTMENTS]))))
    return found


def _create_user(
    db: Session, admin: User, password: str, email: str, name: str, role: str, memberships: dict[int, str]
) -> User:
    user, token, _ = users.create_user(
        db, admin, email=email, full_name=name, global_role=role, memberships=memberships
    )
    invitations.accept(db, token, password)
    return user


def run(db: Session, password: str, today: date) -> dict[str, int]:
    admin = create_console_user(
        db, email=ADMIN[0], full_name=ADMIN[1], password=password, global_role="admin", actor_id=None
    )
    # El de infraestructura sale en "Indicadores – Infraestructura" (tipo del departamento, reglas-negocio §4.1)
    depts = {
        code: departments.create(db, admin, code=code, name=name, kind=INFRA_KIND if code == "INF" else "areas")
        for code, name in DEPARTMENTS
    }

    globals_ = {email: _create_user(db, admin, password, email, name, role, {}) for email, name, role in GLOBAL_USERS}
    titular = globals_["coordinacion.titular@example.com"]
    suplente = globals_["coordinacion.suplente@example.com"]

    responsibles: dict[str, dict[str, User]] = {}
    for code, dept in depts.items():
        created = [
            _create_user(db, admin, password, email, name, "usuario", {dept.id: role})
            for email, name, role in _dept_users(code)
        ]
        responsibles[code] = {"r1": created[1], "r2": created[2], "suplente": suplente}

    email, name, code, role = CONSULTA
    _create_user(db, admin, password, email, name, "usuario", {depts[code].id: role})

    email, name, code, role = PENDING
    users.create_user(db, admin, email=email, full_name=name, global_role="usuario", memberships={depts[code].id: role})
    n_contractors = _contractors(db, admin, titular, password, today)

    start = today - timedelta(days=PLAN_START_DAYS_AGO)
    n_actions = 0
    for code, specs in SPECS.items():
        plan = plans.create(
            db,
            titular,
            department_id=depts[code].id,
            title=f"Plan de acción {code} (prueba)",
            start_date=start,
            end_date=today + timedelta(days=PLAN_END_IN_DAYS),
        )
        for spec in specs:
            responsible = responsibles[code][spec.responsible]
            action = actions.create(
                db,
                titular,
                plan.id,
                today=today,
                finding=spec.finding,
                action_text=spec.action_text,
                expected_evidence=spec.expected_evidence,
                finding_type="nc_menor",
                start_date=start if spec.with_start else None,
                due_date=today + timedelta(days=spec.due_in_days),
                responsible_id=responsible.id,
            )
            if spec.reschedule_days:
                actions.update(
                    db,
                    titular,
                    action.id,
                    {"due_date": action.due_date + timedelta(days=spec.reschedule_days)},
                    reason="El área pidió más plazo por paradas de planta (dato de prueba)",
                )
            # El suplente no se aprueba ni se cancela a sí mismo: sus acciones las gestiona el titular.
            _drive(db, action, spec.status, responsible=responsible, coordinator=titular, today=today)
            n_actions += 1
    n_actions += _infra_plan(db, titular, depts["INF"], responsibles["INF"], today)
    return {
        "departamentos": len(depts),
        "usuarios": len(seed_emails()),
        "planes": len(SPECS) + 1,
        "acciones": n_actions,
        "contratistas": n_contractors,
    }


def _contractors(db: Session, admin: User, titular: User, password: str, today: date) -> int:
    """Gestora y revisores (marcas y temas los pone el Aprobador), contratistas ficticios creados por la gestora y,
    en el primero, un cuestionario a medias: un documento aceptado, otros por revisar, un «No» y un «N/A»."""
    by_topic: dict[Topic, list[int]] = {t: [] for t in Topic}
    gestora = None
    reviewers: dict[Topic, User] = {}
    for email, name, manager, topics in CONTRACTOR_USERS:
        user = _create_user(db, admin, password, email, name, "usuario", {})
        reviewers.update(dict.fromkeys(topics, user))
        users.set_contractor_flags(db, titular, user, manager=manager, reviewer=bool(topics))
        for t in topics:
            by_topic[t].append(user.id)
        gestora = gestora or (user if manager else None)
    for topic, ids in by_topic.items():
        if ids:
            contractor_reviewers.set_topic(db, titular, topic, ids)
    # Responsable de los compromisos (§11.10): crea el departamento «Contratistas» y su plan
    contractor_commitments.set_responsible(db, titular, gestora.id, today=today)
    created = []
    for i, (name, cats, contact, phone, email) in enumerate(CONTRACTORS):
        fields = {
            "name": name,
            "contact_name": contact,
            "phone": phone,
            "email": email,
            "activity_scope": "servicio_general",
        }
        if i == 0:
            fields.update(
                legal_name=name.replace(" (prueba)", ", S.A. (prueba)"),
                tax_id="0000000-0",
                legal_representative="Representante Ficticio",
                workers_assigned=6,
                risk_level="medio",
            )
        created.append(contractors.create(db, gestora, fields, cats))
    _questionnaire(db, gestora, reviewers, created[0].id, today)
    return len(CONTRACTORS)


def _questionnaire(db: Session, gestora: User, reviewers: dict[Topic, User], cid: int, today: date) -> None:
    for key, text in (("legal.escritura", "Escritura ficticia"), ("legal.rtu", "RTU ficticia")):
        contractor_answers.upload_file(db, gestora, cid, key, BytesIO(fake_files.pdf(text)), f"{key}.pdf")
    contractor_answers.upload_file(db, gestora, cid, "sso.epp", BytesIO(fake_files.png()), "entrega-epp.png")
    no = contractor_answers.answer(
        db,
        gestora,
        cid,
        "sso.matriz_peligros",
        answer=Answer.NO,
        commitment=min(today + timedelta(days=60), TEMPLATE.commitment_cap),
        note=None,
        today=today,
    )
    contractor_answers.answer(
        db,
        gestora,
        cid,
        "ambiental.licencia",
        answer=Answer.NA,
        commitment=None,
        note="No genera impacto (prueba)",
        today=today,
    )
    legal = contractor_answers.latest_by_contractor(db, [cid])[cid]["legal.escritura"]
    contractor_answers.review(db, reviewers[Topic.LEGAL], legal.id, accept=True, today=today)
    contractor_answers.review(db, reviewers[Topic.SSO], no.id, accept=True, today=today)


def _infra_plan(db: Session, titular: User, dept: Department, people: dict[str, User], today: date) -> int:
    """Plan ficticio estilo Infraestructura: distritos, fincas, categorías y prioridades inventados, con vencidas,
    completadas, alguna fecha posterior al fin del plan y una acción que el jefe se asigna a sí mismo."""
    end = today + timedelta(days=PLAN_END_IN_DAYS)
    plan = plans.create(
        db,
        titular,
        department_id=dept.id,
        title="Plan de infraestructura de fincas (prueba)",
        start_date=today - timedelta(days=PLAN_START_DAYS_AGO),
        end_date=end,
    )
    for i in range(INFRA_ACTIONS):
        district, farms = INFRA_PLACES[i % len(INFRA_PLACES)]
        category = INFRA_CATEGORIES[(i // 2) % len(INFRA_CATEGORIES)]
        status = Status.COMPLETADA if i % 5 == 0 else Status.EN_PROGRESO if i % 5 == 1 else Status.PENDIENTE
        responsible = people["r1"] if i % 2 else people["r2"]
        action = actions.create(
            db,
            titular,
            plan.id,
            today=today,
            action_text=f"Mejora ficticia de {category.lower()} n.º {i + 1}",
            priority=INFRA_PRIORITIES[i % 3],
            district=district,
            farm=farms[(i // 3) % 2],
            category=category,
            area=INFRA_AREAS[i % len(INFRA_AREAS)],
            start_date=today - timedelta(days=30),
            due_date=today + timedelta(days=-20 + i * 4),  # de vencidas a algunas después del fin del plan
            responsible_id=responsible.id,
        )
        _drive(db, action, status, responsible=responsible, coordinator=titular, today=today)
    jefe = next(u for u in db.scalars(select(User).where(User.email == f"jefe.{dept.code.lower()}@example.com")))
    own = actions.create(
        db,
        jefe,
        plan.id,
        today=today,
        action_text="Revisar en campo los techos reparados (acción del propio jefe, prueba)",
        priority="media",
        district=INFRA_PLACES[0][0],
        farm=INFRA_PLACES[0][1][0],
        category="Techos",
        area=INFRA_AREAS[0],
        due_date=today + timedelta(days=45),
        responsible_id=jefe.id,
    )
    _drive(db, own, Status.EN_PROGRESO, responsible=jefe, coordinator=titular, today=today)
    return INFRA_ACTIONS + 1


def main(session_factory: sessionmaker[Session] | None = None, today: date | None = None) -> int:
    if get_settings().env == "production":
        print("make seed solo es para desarrollo: se niega a correr en producción (ENV=production).", file=sys.stderr)
        return 1
    password = os.environ.get("SEED_PASSWORD", "")
    if not password:
        print(
            "Falta la variable SEED_PASSWORD. Uso: "
            "read -rs SEED_PASSWORD && export SEED_PASSWORD && make seed; unset SEED_PASSWORD",
            file=sys.stderr,
        )
        return 1
    if len(password) < MIN_PASSWORD_LEN:
        print(f"SEED_PASSWORD debe tener al menos {MIN_PASSWORD_LEN} caracteres.", file=sys.stderr)
        return 1
    if session_factory is None:
        from app.db import SessionLocal

        session_factory = SessionLocal
    today = today or plant_today()

    with session_factory() as db:
        if found := _existing(db):
            print(f"Ya existen datos de prueba ({', '.join(sorted(found))}). No se creó nada.")
            return 0
        try:
            totals = run(db, password, today)
        except Exception as e:  # los servicios hacen commit por llamada: puede quedar a medias
            # Solo el mensaje de los servicios (español, sin datos); el texto de un error de BD trae los
            # parámetros de la sentencia (hashes de contraseña o de token) y no se imprime.
            motivo = e.mensaje if isinstance(e, ServiceError) else type(e).__name__
            print(
                f"El seed se interrumpió ({motivo}). Pudo quedar a medias: vacía la BD de desarrollo y vuelve a "
                "correrlo.",
                file=sys.stderr,
            )
            return 1

    print(
        f"Datos de prueba creados (hoy en la planta: {today.isoformat()}): "
        + ", ".join(f"{v} {k}" for k, v in totals.items())
        + "."
    )
    print("Usuarios (contraseña: la de SEED_PASSWORD; el último aún no tiene, su invitación está pendiente):")
    for email in [e for e in seed_emails() if e != PENDING[0]] + [PENDING[0]]:
        print(f"  {email}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

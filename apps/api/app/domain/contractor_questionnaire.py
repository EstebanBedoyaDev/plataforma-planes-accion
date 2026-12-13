"""Cuestionario de alta de proveedor crítico RSPO, CUM-FOR-RSPO-01 v4.0 (docs/reglas-negocio.md §11.5–§11.6). Puro.

- La plantilla vive en código y es inmutable: cada contratista guarda la versión con la que nació y una prueba fija la
  huella de la v4 (`V4_FINGERPRINT`). Una versión nueva es otra constante, nunca una edición de esta.
- Cada requisito tiene clave estable, sección, tema de revisión, nombre corto (el de los mensajes y la bandeja), el
  texto del formulario y su regla de aplicabilidad. La pregunta «¿cuántos trabajadores…?» de la sección 3 no es un
  requisito: es el dato «trabajadores asignados al servicio» de la ficha (decisión del cliente, 2026-12-07).
- Aplicabilidad (decisiones 2026-12-07): la sección 5 solo con alcance «cadena de suministro» o «cultivo o
  extractora»; en SSO, con menos de 10 trabajadores asignados aplican Plan de Prevención, Monitor y Registro del
  monitor, y con 10 o más, Plan de SSO y Comité bipartito. Sin el dato, el requisito queda sin determinar.
- Respuestas: «Sí» con archivos o, sin archivo, con observación obligatoria (la declaración de la sección 6 exige
  archivo y solo admite «Sí»); «No» con fecha de compromiso entre hoy de la planta y el tope de la plantilla;
  «N/A» con explicación. Los errores nunca repiten el valor recibido.
- Estado del contratista, calculado y nunca guardado: completo, con compromisos o pendiente.
- Etapa 2 (2026-12-08): un requisito aceptado puede **reabrirse** (vuelve a «falta», como un rechazado) y un «Sí» puede
  llevar **«Vence el»**: aceptado y vencido cuenta como «falta» (calculado con `today`, nunca guardado).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from app.domain.contractors import Scope, Topic

NOTE_MAX_LEN = 500
EXPIRY_WARNING_DAYS = 30  # «Vence pronto» y aviso a los gestores (decisión 2026-12-08)
EXPIRY_MAX = date(2099, 12, 31)
SSO_THRESHOLD = 10  # trabajadores asignados: Guatemala, monitor y Plan de Prevención por debajo; comité y Plan de SSO


class Answer(StrEnum):
    SI = "si"
    NO = "no"
    NA = "na"


class Review(StrEnum):
    POR_REVISAR = "por_revisar"
    ACEPTADO = "aceptado"
    RECHAZADO = "rechazado"
    REEMPLAZADA = "reemplazada"  # un envío nuevo la sustituyó antes de revisarla
    REABIERTA = "reabierta"  # el Aprobador reabrió un aceptado (etapa 2): vuelve a «falta», como un rechazado
    RETIRADA = "retirada"  # se quitó por error antes de revisarla (fase 11): como si no se hubiera enviado


# Envíos que ya no son el estado de su requisito: nunca son «el último» ni cuentan como duplicado (§11.5).
SUPERSEDED = (Review.REEMPLAZADA, Review.RETIRADA)


class Applies(StrEnum):
    YES = "aplica"
    NO = "no_aplica"
    UNKNOWN = "sin_determinar"


class Status(StrEnum):
    PENDIENTE = "pendiente"
    CON_COMPROMISOS = "con_compromisos"
    COMPLETO = "completo"


class AnswerError(ValueError):
    """Respuesta inválida: texto en español, sin el valor recibido."""


@dataclass(frozen=True)
class Ficha:
    """Lo de la ficha que decide la aplicabilidad y si está completa."""

    workers_assigned: int | None
    activity_scope: Scope | str | None
    legal_name: str | None = None
    tax_id: str | None = None
    legal_representative: str | None = None
    risk_level: str | None = None


# Datos de la ficha (sección 0) que debe tener un contratista «Completo», en el orden en que se muestran.
FICHA_REQUIRED: tuple[tuple[str, str], ...] = (
    ("legal_name", "Razón social"),
    ("tax_id", "NIT"),
    ("legal_representative", "Representante legal"),
    ("workers_assigned", "Trabajadores asignados al servicio"),
    ("activity_scope", "Alcance de la actividad"),
    ("risk_level", "Nivel de riesgo"),
)


# ---------- reglas de aplicabilidad (por nombre: el nombre entra en la huella) ----------


def _always(_: Ficha) -> Applies:
    return Applies.YES


def _below_threshold(f: Ficha) -> Applies:
    if f.workers_assigned is None:
        return Applies.UNKNOWN
    return Applies.YES if f.workers_assigned < SSO_THRESHOLD else Applies.NO


def _from_threshold(f: Ficha) -> Applies:
    if f.workers_assigned is None:
        return Applies.UNKNOWN
    return Applies.YES if f.workers_assigned >= SSO_THRESHOLD else Applies.NO


def _palm_supply(f: Ficha) -> Applies:
    if f.activity_scope is None:
        return Applies.UNKNOWN
    scope = Scope(f.activity_scope)
    return Applies.YES if scope in (Scope.CADENA_SUMINISTRO, Scope.CULTIVO_EXTRACTORA) else Applies.NO


RULES: dict[str, Callable[[Ficha], Applies]] = {
    "siempre": _always,
    "sso_menos_de_10": _below_threshold,
    "sso_10_o_mas": _from_threshold,
    "cadena_o_cultivo": _palm_supply,
}
# Dato de la ficha del que depende cada regla (para decir qué falta).
RULE_DATUM = {
    "sso_menos_de_10": "workers_assigned",
    "sso_10_o_mas": "workers_assigned",
    "cadena_o_cultivo": "activity_scope",
}

ALL_ANSWERS = frozenset(Answer)


@dataclass(frozen=True)
class Requirement:
    key: str
    section: int
    topic: Topic
    short_name: str
    text: str
    rule: str = "siempre"
    answers: frozenset[Answer] = ALL_ANSWERS
    file_required: bool = False  # «Sí» solo con archivo (la declaración firmada)


@dataclass(frozen=True)
class Template:
    code: str
    version: str
    commitment_cap: date
    sections: dict[int, str]
    requirements: tuple[Requirement, ...]
    by_key: dict[str, Requirement] = field(init=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "by_key", {r.key: r for r in self.requirements})


def _r(key: str, section: int, topic: Topic, short: str, text: str, **kw) -> Requirement:
    return Requirement(key=key, section=section, topic=topic, short_name=short, text=text, **kw)


L, W, S, A, T = Topic.LEGAL, Topic.LABORAL, Topic.SSO, Topic.AMBIENTAL, Topic.TRAZABILIDAD

TEMPLATE = Template(
    code="CUM-FOR-RSPO-01",
    version="4.0",
    commitment_cap=date(2027, 12, 31),
    sections={
        1: "Legalidad y debida diligencia",
        2: "Trabajo y derechos humanos",
        3: "Salud y Seguridad Ocupacional (SSO)",
        4: "Medioambiente y comunidades",
        5: "Origen y trazabilidad de palma",
        6: "Declaración del proveedor",
    },
    requirements=(
        # 1. Legalidad y debida diligencia
        _r("legal.escritura", 1, L, "Escritura constitutiva",
           "Escritura constitutiva y sus modificaciones relevantes, si es sociedad. Puede aceptarse un extracto "
           "registral verificable que acredite la misma información."),
        _r("legal.dpi_representante", 1, L, "DPI del representante legal",
           "DPI o pasaporte vigente del representante legal, apoderado o proveedor individual que firma."),
        _r("legal.nombramiento", 1, L, "Nombramiento del representante",
           "Nombramiento vigente del representante legal o poder que faculte al firmante para contratar, con "
           "constancia de inscripción cuando corresponda."),
        _r("legal.licencia_operacion", 1, L, "Licencia de operación",
           "Autorización, licencia o permiso vigente para operar la actividad contratada, si está regulada."),
        _r("legal.patente", 1, L, "Patente de comercio",
           "Patente de Comercio de Sociedad y Patente de Comercio de Empresa, según corresponda al proveedor."),
        _r("legal.rtu", 1, L, "Constancia RTU",
           "Constancia actualizada de inscripción en el Registro Tributario Unificado (RTU), con NIT."),
        _r("legal.subcontratistas", 1, L, "Subcontratistas identificados",
           "¿Identifica los subcontratistas que intervendrán y acepta trasladarles los requisitos aplicables?"),
        _r("legal.verificaciones", 1, L, "Aceptación de verificaciones",
           "¿Acepta la verificación documental y las auditorías razonables previstas en el contrato?"),
        # 2. Trabajo y derechos humanos
        _r("laboral.trabajo_infantil", 2, W, "Política de trabajo infantil",
           "Cuenta con una política de no contratación del trabajo infantil."),
        _r("laboral.trabajo_forzoso", 2, W, "Política de trabajo forzoso",
           "¿Cuenta con una política formal que prohíba el trabajo forzoso y la retención indebida de documentos "
           "personales de los trabajadores?"),
        _r("laboral.cuotas_reclutamiento", 2, W, "Sin cuotas de reclutamiento",
           "¿Garantiza que el trabajador no pague cuotas de reclutamiento?"),
        _r("laboral.salarios", 2, W, "Salarios y seguridad social",
           "¿Cumple las obligaciones legales sobre salarios, jornadas, prestaciones y seguridad social?"),
        _r("laboral.libertad_asociacion", 2, W, "Libertad de asociación",
           "¿Cuenta con una política formal que garantice el respeto a la libertad de asociación y el derecho a la "
           "negociación colectiva de los trabajadores?"),
        _r("laboral.acoso", 2, W, "Política contra acoso y discriminación",
           "¿Cuenta con una política formal que prohíba la discriminación, el acoso y cualquier forma de violencia "
           "en el entorno laboral?"),
        _r("laboral.quejas", 2, W, "Mecanismo de quejas",
           "¿Dispone de un mecanismo accesible de quejas con prohibición de represalias?"),
        _r("laboral.remediacion", 2, W, "Procedimiento de remediación",
           "¿Cuenta con un procedimiento establecido para investigar, atender y corregir los impactos laborales o "
           "vulneraciones de derechos humanos identificados?"),
        # 3. SSO (el número de trabajadores es un dato de la ficha)
        _r("sso.matriz_peligros", 3, S, "Matriz de peligros",
           "¿Cuenta con matriz de identificación de peligros y evaluación de riesgos?"),
        _r("sso.epp", 3, S, "Entrega de EPP",
           "¿Tiene registros de entrega de equipo de protección personal (EPP) conforme a su matriz de riesgos?"),
        _r("sso.plan_prevencion", 3, S, "Plan de Prevención",
           "¿Cuenta con Plan de Prevención de Riesgos Laborales (menos de 10 trabajadores), debidamente registrado "
           "o autorizado conforme a la normativa aplicable?", rule="sso_menos_de_10"),
        _r("sso.plan_sso", 3, S, "Plan de SSO",
           "¿Cuenta con Plan de Salud y Seguridad Ocupacional (10 o más trabajadores), debidamente registrado o "
           "autorizado conforme a la normativa aplicable?", rule="sso_10_o_mas"),
        _r("sso.comite_bipartito", 3, S, "Comité bipartito",
           "¿Cuenta con comité bipartito de SSO registrado, cuando tiene 10 o más trabajadores?", rule="sso_10_o_mas"),
        _r("sso.monitor", 3, S, "Monitor de SSO",
           "¿Cuenta con monitor de SSO cuando tiene menos de 10 trabajadores?", rule="sso_menos_de_10"),
        _r("sso.registro_monitor", 3, S, "Registro del monitor",
           "¿Cuenta con nombramiento y registro del monitor o monitores de SSO ante la autoridad competente, según "
           "corresponda?", rule="sso_menos_de_10"),
        _r("sso.capacitacion", 3, S, "Capacitación en SSO",
           "¿Conserva evidencia de capacitación e inducción de trabajadores en SSO?"),
        _r("sso.vigilancia_medica", 3, S, "Vigilancia médica",
           "¿Cuenta con vigilancia epidemiológica y evaluaciones médicas ocupacionales cuando son exigibles por ley "
           "o por el riesgo?"),
        _r("sso.emergencias", 3, S, "Plan de emergencias",
           "¿Dispone de plan de respuesta ante emergencias y evidencia de simulacros?"),
        _r("sso.registro_accidentes", 3, S, "Registro de accidentes",
           "¿Registra e investiga los accidentes e incidentes laborales?"),
        _r("sso.notificacion_accidentes", 3, S, "Notificación de accidentes",
           "¿Conserva evidencia de notificación de los accidentes e incidentes laborales al ministerio de trabajo, "
           "cuando legalmente procede?"),
        # 4. Medioambiente y comunidades
        _r("ambiental.licencia", 4, A, "Licencia ambiental",
           "¿Cuenta con los permisos ambientales exigibles a su actividad? Adjuntar licencia ambiental."),
        _r("ambiental.residuos", 4, A, "Plan de residuos sólidos", "Cuenta con un plan integrado de residuos sólidos."),
        # 5. Origen y trazabilidad de palma (solo RFF, aceite o cadena de suministro)
        _r("traza.origen_rff", 5, T, "Origen de RFF",
           "¿Identifica el origen de los racimos de fruta fresca (RFF) o productos de palma que suministra?",
           rule="cadena_o_cultivo"),
        _r("traza.ubicacion_fincas", 5, T, "Ubicación de fincas de origen",
           "¿Dispone de identificación y ubicación verificable de las fincas o productores de origen, cuando "
           "suministra RFF?", rule="cadena_o_cultivo"),
        _r("traza.legalidad_tierra", 5, T, "Legalidad del origen y la tierra",
           "¿Cuenta con evidencia pertinente de legalidad del origen y derechos sobre la tierra, cuando suministra "
           "RFF?", rule="cadena_o_cultivo"),
        _r("traza.registros_entregas", 5, T, "Registros de origen y entregas",
           "¿Conserva registros que vinculen origen, volúmenes y entregas de producto?", rule="cadena_o_cultivo"),
        _r("traza.intermediarios", 5, T, "Intermediarios",
           "¿Identifica a los intermediarios involucrados cuando el suministro de RFF es indirecto?",
           rule="cadena_o_cultivo"),
        _r("traza.segregacion", 5, T, "Segregación o balance de masas",
           "¿Aplica los controles de segregación o balance de masas que correspondan al modelo RSPO declarado, si "
           "participa en una cadena certificada?", rule="cadena_o_cultivo"),
        _r("traza.certificacion_rspo", 5, T, "Certificación RSPO",
           "¿Puede acreditar la certificación o licencia RSPO cuando la actividad y las declaraciones comerciales la "
           "requieran?", rule="cadena_o_cultivo"),
        # 6. Declaración del proveedor (la revisa Legal)
        _r("legal.declaracion", 6, L, "Declaración firmada",
           "Declaro que la información suministrada es verdadera y verificable, que justificaré las respuestas N/A, "
           "comunicaré oportunamente cambios e incumplimientos relevantes y facilitaré las verificaciones pactadas "
           "contractualmente. Esta declaración no equivale a una certificación RSPO. (Firmada: nombre, cargo, "
           "empresa, lugar y fecha.)", answers=frozenset({Answer.SI}), file_required=True),
    ),
)  # fmt: skip

TEMPLATES = {(TEMPLATE.code, TEMPLATE.version): TEMPLATE}


def fingerprint(t: Template) -> str:
    """Huella estable de una plantilla (todo lo que la define, en orden)."""
    data = {
        "code": t.code,
        "version": t.version,
        "cap": t.commitment_cap.isoformat(),
        "sections": {str(k): v for k, v in sorted(t.sections.items())},
        "requirements": [
            [r.key, r.section, r.topic.value, r.short_name, r.text, r.rule, sorted(r.answers), r.file_required]
            for r in t.requirements
        ],
    }
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


V4_FINGERPRINT = "26e6b801059580c139554c9459cfc93376dc55aa8ad1a189ed26871f57e013e6"


def template_for(code: str, version: str) -> Template:
    return TEMPLATES[(code, version)]


def applicable(r: Requirement, ficha: Ficha) -> Applies:
    return RULES[r.rule](ficha)


# ---------- respuestas ----------


def _ensure_allowed(r: Requirement, answer: Answer) -> None:
    if answer not in r.answers:
        raise AnswerError("Este requisito solo admite «Sí» con el documento firmado")


def clean_note(note: str | None, *, what: str) -> str:
    text = " ".join((note or "").split())
    if not text:
        raise AnswerError(f"Falta {what}")
    if len(text) > NOTE_MAX_LEN:
        raise AnswerError(f"{what[0].upper()}{what[1:]} admite como máximo {NOTE_MAX_LEN} caracteres")
    return text


def validate_note(r: Requirement, answer: Answer, note: str | None) -> str:
    """«N/A» con explicación o «Sí» sin archivo con observación (no para requisitos que exigen archivo)."""
    _ensure_allowed(r, answer)
    if answer is Answer.NA:
        return clean_note(note, what="la explicación de por qué no aplica")
    if answer is Answer.SI:
        if r.file_required:
            raise AnswerError("Este requisito exige adjuntar el documento")
        return clean_note(note, what="la observación (sin archivo, explica cómo se cumple)")
    raise AnswerError("Respuesta no válida")


def validate_no(r: Requirement, commitment: date | None, *, today: date, cap: date | None = None) -> date:
    """«No» exige la fecha en que se cumplirá: desde hoy de la planta hasta el tope de la plantilla."""
    _ensure_allowed(r, Answer.NO)
    cap = cap or TEMPLATE.commitment_cap
    if commitment is None:
        raise AnswerError("Falta la fecha de compromiso")
    if commitment < today:
        raise AnswerError("La fecha de compromiso no puede ser anterior a hoy")
    if commitment > cap:
        raise AnswerError(f"La fecha de compromiso no puede pasar del {cap:%d/%m/%Y}")
    return commitment


def validate_expiry(expires_on: date | None, *, today: date | None) -> date | None:
    """«Vence el» (opcional): desde hoy de la planta. Para licencias, patente, DPI, RTU…"""
    if expires_on is None:
        return None
    if today is None:
        raise ValueError("validate_expiry: falta today")  # error de programación: los routers siempre lo pasan
    if expires_on < today:
        raise AnswerError("La fecha de vencimiento no puede ser anterior a hoy")
    if expires_on > EXPIRY_MAX:
        raise AnswerError("La fecha de vencimiento no es válida")
    return expires_on


class Expiry(StrEnum):
    VENCE_PRONTO = "vence_pronto"
    VENCIDO = "vencido"


def expiry_of(expires_on: date | None, today: date) -> Expiry | None:
    """Vencido si la fecha ya pasó; vence pronto si faltan 0–30 días (el día del vencimiento aún vale)."""
    if expires_on is None:
        return None
    if expires_on < today:
        return Expiry.VENCIDO
    if (expires_on - today).days <= EXPIRY_WARNING_DAYS:
        return Expiry.VENCE_PRONTO
    return None


def validate_optional_note(note: str | None) -> str | None:
    """Observación opcional de un «Sí» con archivos."""
    if note is None or not note.strip():
        return None
    return clean_note(note, what="la observación")


# ---------- estado ----------


@dataclass(frozen=True)
class State:
    """Último envío de un requisito: respuesta y revisión."""

    answer: Answer
    review: Review
    expires_on: date | None = None  # «Vence el» de un «Sí»


@dataclass(frozen=True)
class Evaluation:
    status: Status
    checked: int  # aplicables aceptados
    total: int  # aplicables
    missing: list[str]  # nombres cortos aplicables aún no aceptados
    to_request: list[str]  # sin respuesta o rechazados: lo que se pide al contratista
    missing_ficha: list[str]  # datos de la ficha que faltan
    expiring: list[str] = field(default_factory=list)  # aceptados que vencen en 0–30 días
    expired: list[str] = field(default_factory=list)  # aceptados vencidos: cuentan como «falta»


def evaluate(
    ficha: Ficha, states: Mapping[str, State], template: Template = TEMPLATE, *, today: date | None = None
) -> Evaluation:
    """Completo = todo lo aplicable aceptado (y no vencido), nada sin determinar y ficha completa; con compromisos si
    alguno de esos es un «No» aceptado. Lo demás, pendiente. Las respuestas a requisitos que ya no aplican no cuentan.
    Sin `today` no se miran los vencimientos (solo pruebas de la etapa 1): los servicios siempre lo pasan."""
    applies = [r for r in template.requirements if applicable(r, ficha) is Applies.YES]
    unknown = any(applicable(r, ficha) is Applies.UNKNOWN for r in template.requirements)

    def expiry(r: Requirement) -> Expiry | None:
        s = states.get(r.key)
        if today is None or s is None or s.review is not Review.ACEPTADO:
            return None
        return expiry_of(s.expires_on, today)

    expired = [r for r in applies if expiry(r) is Expiry.VENCIDO]
    checked = [r for r in applies if (s := states.get(r.key)) and s.review is Review.ACEPTADO and r not in expired]
    missing = [r.short_name for r in applies if r not in checked]
    to_request = [
        r.short_name
        for r in applies
        if (s := states.get(r.key)) is None
        or s.review in (Review.RECHAZADO, Review.REABIERTA, *SUPERSEDED)
        or r in expired
    ]
    missing_ficha = [label for f, label in FICHA_REQUIRED if getattr(ficha, f) in (None, "")]
    if missing or unknown or missing_ficha:
        status = Status.PENDIENTE
    elif any(states[r.key].answer is Answer.NO for r in checked):
        status = Status.CON_COMPROMISOS
    else:
        status = Status.COMPLETO
    return Evaluation(
        status,
        len(checked),
        len(applies),
        missing,
        to_request,
        missing_ficha,
        expiring=[r.short_name for r in applies if expiry(r) is Expiry.VENCE_PRONTO],
        expired=[r.short_name for r in expired],
    )

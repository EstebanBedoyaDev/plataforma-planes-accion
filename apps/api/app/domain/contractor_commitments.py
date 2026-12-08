"""Compromisos de contratistas como plan de acción (decisión del cliente, 2026-12-08; reglas-negocio §11.10). Puro: los
textos fijos de las acciones y de sus cambios. Ninguno lleva textos libres del cuestionario; el hallazgo lleva el nombre
de la empresa, que es dato personal en algunos casos (comedores): nunca va a audit_log, avisos ni logs."""

from collections.abc import Iterable

from app.domain.contractors import CATEGORY_LABEL, TOPIC_LABEL, Category, Topic

DEPARTMENT_CODE = "CONTR"
DEPARTMENT_NAME = "Contratistas"
PLAN_TITLE = "Compromisos de contratistas"
AREA_MAX = 100  # actions.area

RESCHEDULE_REASON = "Nueva fecha de compromiso aceptada en Contratistas"
COMPLETION_NOTE = "Verificado en Contratistas"
CANCEL_NA = "Aceptado como N/A en Contratistas"
CANCEL_REOPENED = "Requisito reabierto en Contratistas"
CANCEL_NOT_APPLICABLE = "El requisito ya no aplica en Contratistas"
CANCEL_INACTIVE = "Contratista desactivado en Contratistas"


def finding_text(company: str, short_name: str) -> str:
    return f"{company}: falta {short_name}"


def action_text(short_name: str) -> str:
    return f"Presentar {short_name}"


def category_text(topic: Topic) -> str:
    return TOPIC_LABEL[topic]


def area_text(categories: Iterable[str]) -> str | None:
    """Etiquetas de las categorías del contratista unidas por «, », recortadas al largo de la columna."""
    order = list(Category)
    labels = [CATEGORY_LABEL[c] for c in sorted({Category(c) for c in categories}, key=order.index)]
    text = ", ".join(labels)
    if not text:
        return None
    return text if len(text) <= AREA_MAX else text[: AREA_MAX - 1].rstrip(", ") + "…"

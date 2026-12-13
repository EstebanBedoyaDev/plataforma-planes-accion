"""Exportación de contratistas para auditoría (decisión del cliente, 2026-12-08; reglas-negocio §11.11). Puro: textos de
las celdas, códigos de requisito, nombres de archivo saneados y neutralización de fórmulas. Sin datos personales:
nunca contacto, teléfono, correo, representante ni NIT."""

import re
import unicodedata
from datetime import date

from app.domain.contractor_questionnaire import SUPERSEDED, Answer, Applies, Expiry, Requirement, Review, Template

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
STATUS_LABEL = {"pendiente": "Pendiente", "con_compromisos": "Con compromisos", "completo": "Completo"}
ANSWER_LABEL = {Answer.SI: "Sí", Answer.NO: "No", Answer.NA: "N/A"}
REVIEW_LABEL = {
    Review.POR_REVISAR: "Por revisar",
    Review.ACEPTADO: "Aceptado",
    Review.RECHAZADO: "Rechazado",
    Review.REEMPLAZADA: "Reemplazado",
    Review.REABIERTA: "Reabierto",
    Review.RETIRADA: "Retirado",
}


def safe(value: object) -> object:
    """Texto que Excel no interpreta como fórmula (inyección CSV/fórmulas): se antepone un apóstrofo."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def fmt(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def codes(template: Template) -> dict[str, str]:
    """`S1-03`: sección y orden del requisito dentro de su sección, como en el formato del cliente."""
    out: dict[str, str] = {}
    counter: dict[int, int] = {}
    for r in template.requirements:
        counter[r.section] = counter.get(r.section, 0) + 1
        out[r.key] = f"S{r.section}-{counter[r.section]:02d}"
    return out


def slug(text: str, max_len: int = 60) -> str:
    """Nombre de carpeta sin acentos ni símbolos: «Patente de comercio» → «Patente-de-comercio»."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", plain)
    return "-".join(words)[:max_len].strip("-") or "requisito"


def requirement_cell(
    applies: Applies,
    review: Review | None,
    answer: Answer | None,
    commitment: date | None,
    expiry: Expiry | None,
) -> str:
    """Estado de un requisito en la hoja: lo mismo que ve la ficha, en una palabra."""
    if applies is Applies.NO:
        return "No aplica"
    if applies is Applies.UNKNOWN:
        return "Falta un dato de la ficha"
    if review is None or review in SUPERSEDED:
        return "Falta"
    if review is Review.ACEPTADO:
        if expiry is Expiry.VENCIDO:
            return "Vencido"
        if answer is Answer.NO:
            return f"No · {fmt(commitment)}"
        if answer is Answer.NA:
            return "N/A"
        return "Aceptado"
    return REVIEW_LABEL[review]


def header(r: Requirement, code: str) -> str:
    return f"{code} {r.short_name}"

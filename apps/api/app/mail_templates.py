"""Plantillas de correo de los avisos (reglas-negocio §5.3). Puro: recibe datos ya calculados y arma el mensaje.

Contenido mínimo: NUNCA el texto de la acción, del hallazgo, de la evidencia ni de los comentarios (pueden traer
datos de salud o maternidad). Sí: departamento, título del plan, N.º, fecha límite (dd/mm/aaaa), condición y el
enlace a la acción. Asunto fijo sin datos de usuario (sin saltos de línea posibles). HTML simple con todo dato de
usuario escapado; sin imágenes remotas ni rastreo. Cabecera `Auto-Submitted: auto-generated`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from html import escape

from app.domain.alerts import PLAN_KINDS, NoticeKind
from app.domain.condition import Condition

# Nombre visible de la app (marca del cliente) en asunto, saludo y pie; el código conserva sus nombres.
APP_NAME = "Agroaceite en Acción"

CONDITION_LABEL = {
    Condition.AL_DIA: "Al día",
    Condition.POR_VENCER: "Por vencer",
    Condition.VENCIDA: "Vencida",
    Condition.EN_REVISION: "En revisión",
    Condition.CUMPLIDA: "Cumplida",
    Condition.CUMPLIDA_TARDE: "Cumplida tarde",
    Condition.CANCELADA: "Cancelada",
}

KIND_TITLE = {
    NoticeKind.ASIGNADA: "Acción asignada",
    NoticeKind.ASIGNADAS_PLAN: "Acciones asignadas (plan activado)",
    NoticeKind.FECHA_CAMBIADA: "Fecha límite cambiada",
    NoticeKind.FECHAS_CAMBIADAS: "Fechas límite reprogramadas",
    NoticeKind.POR_REVISAR: "Evidencia por revisar",
    NoticeKind.RECHAZADA: "Evidencia rechazada",
    NoticeKind.APROBADA: "Acción aprobada",
    NoticeKind.POR_VENCER: "Por vencer",
    NoticeKind.FALTAN_3: "Vence en pocos días",
    NoticeKind.VENCE_HOY: "Vence hoy",
    NoticeKind.VENCIDA: "Vencida",
    NoticeKind.VENCIDA_RECORDATORIO: "Sigue vencida (recordatorio semanal)",
    NoticeKind.CONTRATISTAS_POR_REVISAR: "Documentos de contratistas por revisar",
    NoticeKind.CONTRATISTA_RECHAZADO: "Documento de contratista rechazado",
    NoticeKind.CONTRATO_POR_VENCER: "Contrato de contratista por vencer",
    NoticeKind.CONTRATO_VENCE_HOY: "Contrato de contratista vence hoy",
    NoticeKind.DOCUMENTO_POR_VENCER: "Documento de contratista por vencer",
}

FOOTER = (
    "Aviso automático de Agroaceite en Acción. No respondas a este correo: entra a la plataforma para ver el detalle."
)


def fmt_date(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "—"


def fmt_pct(value: float | None) -> str:
    return "—" if value is None else f"{round(value * 100)} %"


def days_text(days: int | None) -> str:
    if days is None:
        return ""
    if days < 0:
        return f"{-days} día{'s' if days != -1 else ''} de atraso"
    if days == 0:
        return "vence hoy"
    return f"falta{'n' if days != 1 else ''} {days} día{'s' if days != 1 else ''}"


@dataclass(frozen=True)
class ActionLine:
    """Un aviso de una acción (o de un plan activado, con `count`)."""

    kind: NoticeKind
    department: str
    plan_title: str
    link: str  # URL absoluta
    seq: int | None = None
    due_date: date | None = None
    condition: Condition | None = None
    days: int | None = None
    count: int | None = None  # asignadas_plan y fechas_cambiadas: cuántas acciones


def _plan_detail(x: ActionLine) -> str:
    """Avisos de un plan con varias acciones: cuántas (y la fecha nueva al reprogramar), nunca sus textos."""
    detail = f"{x.count or 0} acción(es) a tu cargo"
    if x.kind == NoticeKind.FECHAS_CAMBIADAS:
        detail += f" · nueva fecha límite {fmt_date(x.due_date)}"
    return detail


@dataclass(frozen=True)
class ListedAction:
    plan_title: str
    seq: int
    due_date: date
    responsible: str | None
    link: str


@dataclass(frozen=True)
class DepartmentSummary:
    department: str
    cumplimiento: float | None
    vencidas: Sequence[ListedAction]
    por_vencer: Sequence[ListedAction]
    en_revision: int
    link: str


@dataclass(frozen=True)
class SummaryRow:
    department: str
    cumplimiento: float | None
    vencidas: int
    por_vencer: int
    en_revision: int


@dataclass(frozen=True)
class PlantSummary:
    rows: Sequence[SummaryRow]
    total: SummaryRow
    link: str


@dataclass(frozen=True)
class ContractorLine:
    """Aviso de contratistas (§11.8): solo un conteo o un enlace, nunca el nombre del contratista ni el documento."""

    kind: NoticeKind
    link: str
    count: int | None = None  # contratistas_por_revisar
    on: date | None = None  # vencimientos: fin del contrato o «Vence el» del documento


def contractor_text(x: ContractorLine) -> str:
    if x.kind == NoticeKind.CONTRATISTAS_POR_REVISAR:
        n = x.count or 0
        return f"Tienes {n} documento{'s' if n != 1 else ''} por revisar"
    if x.kind == NoticeKind.CONTRATO_POR_VENCER:
        return f"Un contrato vence el {fmt_date(x.on)}: pide la renovación"
    if x.kind == NoticeKind.CONTRATO_VENCE_HOY:
        return "Un contrato vence hoy: pide la renovación"
    if x.kind == NoticeKind.DOCUMENTO_POR_VENCER:
        return f"Un documento aceptado vence el {fmt_date(x.on)}: pide el nuevo"
    return "Un revisor rechazó un documento: hay que pedirlo de nuevo"


@dataclass(frozen=True)
class Digest:
    """Todo lo nuevo para una persona en un envío: un solo correo."""

    lines: Sequence[ActionLine] = ()
    departments: Sequence[DepartmentSummary] = ()
    plant: PlantSummary | None = None
    contractors: Sequence[ContractorLine] = ()

    @property
    def size(self) -> int:
        return len(self.lines) + len(self.departments) + (1 if self.plant else 0) + len(self.contractors)


MAX_LISTED = 20  # acciones por lista en un correo (planes grandes, fase 8); el resto: "y N más en la plataforma"


def more_text(hidden: int) -> str:
    return f"y {hidden} más en la plataforma"


def subject(n: int) -> str:
    return f"{APP_NAME}: 1 aviso nuevo" if n == 1 else f"{APP_NAME}: {n} avisos nuevos"


# ---------- texto plano ----------


def _line_text(x: ActionLine) -> list[str]:
    title = KIND_TITLE[x.kind]
    if x.kind in PLAN_KINDS:
        detail = _plan_detail(x)
    else:
        parts = [f"N.º {x.seq}" if x.seq is not None else None, f"fecha límite {fmt_date(x.due_date)}"]
        if x.condition is not None:
            parts.append(CONDITION_LABEL[x.condition])
        if x.kind in (NoticeKind.FALTAN_3, NoticeKind.VENCIDA, NoticeKind.VENCIDA_RECORDATORIO) and x.days is not None:
            parts.append(days_text(x.days))
        detail = " · ".join(p for p in parts if p)
    return [f"- {title}: {x.department} · {x.plan_title}", f"  {detail}", f"  {x.link}"]


def _listed_text(items: Sequence[ListedAction]) -> list[str]:
    if not items:
        return ["  (ninguna)"]
    out = [
        f"  - {i.plan_title} · N.º {i.seq} · {fmt_date(i.due_date)} · {i.responsible or 'Sin responsable'}"
        for i in items[:MAX_LISTED]
    ]
    if len(items) > MAX_LISTED:
        out.append(f"  … {more_text(len(items) - MAX_LISTED)}")
    return out


def _text(d: Digest) -> str:
    out = ["Hola:", "", "Estos son tus avisos nuevos de Agroaceite en Acción.", ""]
    if d.lines:
        out.append("ACCIONES")
        for x in d.lines[:MAX_LISTED]:
            out += _line_text(x)
        if len(d.lines) > MAX_LISTED:
            out.append(f"… {more_text(len(d.lines) - MAX_LISTED)}")
        out.append("")
    if d.contractors:
        out.append("CONTRATISTAS")
        for x in d.contractors:
            out += [f"- {KIND_TITLE[x.kind]}: {contractor_text(x)}", f"  {x.link}"]
        out.append("")
    for s in d.departments:
        out += [
            f"RESUMEN SEMANAL · {s.department}",
            f"Cumplimiento a la fecha: {fmt_pct(s.cumplimiento)}",
            f"Vencidas ({len(s.vencidas)}):",
            *_listed_text(s.vencidas),
            f"Por vencer ({len(s.por_vencer)}):",
            *_listed_text(s.por_vencer),
            f"En revisión: {s.en_revision}",
            s.link,
            "",
        ]
    if d.plant:
        out.append("RESUMEN SEMANAL DE LA PLANTA")
        for r in [*d.plant.rows, d.plant.total]:
            out.append(
                f"- {r.department}: cumplimiento {fmt_pct(r.cumplimiento)} · vencidas {r.vencidas} · "
                f"por vencer {r.por_vencer} · en revisión {r.en_revision}"
            )
        out += [d.plant.link, ""]
    out += ["--", FOOTER]
    return "\n".join(out) + "\n"


# ---------- HTML ----------

TH = 'style="text-align:left;padding:4px 8px;border-bottom:1px solid #ccc"'
TD = 'style="padding:4px 8px;border-bottom:1px solid #eee"'


def _a(url: str, label: str) -> str:
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'


def _line_html(x: ActionLine) -> str:
    if x.kind in PLAN_KINDS:
        detail = escape(_plan_detail(x))
    else:
        parts = [f"N.º {x.seq}" if x.seq is not None else "", f"Fecha límite {fmt_date(x.due_date)}"]
        if x.condition is not None:
            parts.append(CONDITION_LABEL[x.condition])
        if x.kind in (NoticeKind.FALTAN_3, NoticeKind.VENCIDA, NoticeKind.VENCIDA_RECORDATORIO) and x.days is not None:
            parts.append(days_text(x.days))
        detail = escape(" · ".join(p for p in parts if p))
    return (
        f"<li><strong>{escape(KIND_TITLE[x.kind])}</strong>: {escape(x.department)} · {escape(x.plan_title)}<br>"
        f"{detail}<br>{_a(x.link, 'Abrir en la plataforma')}</li>"
    )


def _listed_html(title: str, items: Sequence[ListedAction]) -> str:
    head = f"<p><strong>{escape(title)} ({len(items)})</strong></p>"
    if not items:
        return head + "<p>Ninguna.</p>"
    rows = "".join(
        f"<tr><td {TD}>{escape(i.plan_title)}</td><td {TD}>{_a(i.link, str(i.seq))}</td>"
        f"<td {TD}>{fmt_date(i.due_date)}</td><td {TD}>{escape(i.responsible or 'Sin responsable')}</td></tr>"
        for i in items[:MAX_LISTED]
    )
    more = f"<p>… {escape(more_text(len(items) - MAX_LISTED))}</p>" if len(items) > MAX_LISTED else ""
    return (
        f'{head}<table style="border-collapse:collapse"><tr><th {TH}>Plan</th><th {TH}>N.º</th>'
        f"<th {TH}>Fecha límite</th><th {TH}>Responsable</th></tr>{rows}</table>{more}"
    )


def _html(d: Digest) -> str:
    out = ["<p>Hola:</p><p>Estos son tus avisos nuevos de Agroaceite en Acción.</p>"]
    if d.lines:
        more = f"<p>… {escape(more_text(len(d.lines) - MAX_LISTED))}</p>" if len(d.lines) > MAX_LISTED else ""
        out.append("<h3>Acciones</h3><ul>" + "".join(_line_html(x) for x in d.lines[:MAX_LISTED]) + "</ul>" + more)
    if d.contractors:
        items = "".join(
            f"<li><strong>{escape(KIND_TITLE[x.kind])}</strong>: {escape(contractor_text(x))}<br>"
            f"{_a(x.link, 'Abrir en la plataforma')}</li>"
            for x in d.contractors
        )
        out.append(f"<h3>Contratistas</h3><ul>{items}</ul>")
    for s in d.departments:
        out.append(
            f"<h3>Resumen semanal · {escape(s.department)}</h3>"
            f"<p>Cumplimiento a la fecha: <strong>{escape(fmt_pct(s.cumplimiento))}</strong></p>"
            + _listed_html("Vencidas", s.vencidas)
            + _listed_html("Por vencer", s.por_vencer)
            + f"<p>En revisión: {s.en_revision}</p><p>{_a(s.link, 'Ver indicadores')}</p>"
        )
    if d.plant:
        rows = "".join(
            f"<tr><td {TD}>{escape(r.department)}</td><td {TD}>{escape(fmt_pct(r.cumplimiento))}</td>"
            f"<td {TD}>{r.vencidas}</td><td {TD}>{r.por_vencer}</td><td {TD}>{r.en_revision}</td></tr>"
            for r in [*d.plant.rows, d.plant.total]
        )
        out.append(
            '<h3>Resumen semanal de la planta</h3><table style="border-collapse:collapse">'
            f"<tr><th {TH}>Departamento</th><th {TH}>Cumplimiento a la fecha</th><th {TH}>Vencidas</th>"
            f"<th {TH}>Por vencer</th><th {TH}>En revisión</th></tr>{rows}</table>"
            f"<p>{_a(d.plant.link, 'Ver indicadores')}</p>"
        )
    out.append(f'<hr><p style="color:#666;font-size:12px">{escape(FOOTER)}</p>')
    body = "".join(out)
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8"></head>'
        f'<body style="font-family:Arial,sans-serif;font-size:14px">{body}</body></html>'
    )


# ---------- mensaje ----------


def _headers(msg: EmailMessage, *, sender: str, to: str, subject_text: str) -> None:
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject_text
    msg["Date"] = formatdate(usegmt=True)
    domain = parseaddr(sender)[1].rpartition("@")[2] or None
    msg["Message-ID"] = make_msgid(domain=domain)
    msg["Auto-Submitted"] = "auto-generated"


def render_digest(d: Digest, *, sender: str, to: str) -> EmailMessage:
    msg = EmailMessage()
    _headers(msg, sender=sender, to=to, subject_text=subject(d.size))
    msg.set_content(_text(d))
    msg.add_alternative(_html(d), subtype="html")
    return msg


def render_test(*, sender: str, to: str) -> EmailMessage:
    """Correo de prueba de `make mail-test`: sin ningún dato de la plataforma."""
    msg = EmailMessage()
    _headers(msg, sender=sender, to=to, subject_text=f"{APP_NAME}: correo de prueba")
    text = (
        "Este es un correo de prueba de la configuración SMTP de Agroaceite en Acción.\n"
        "Si lo recibiste, el servidor, el puerto, la seguridad y la contraseña son correctos.\n"
    )
    msg.set_content(text)
    msg.add_alternative(
        f'<!doctype html><html lang="es"><body><p>{escape(text).replace(chr(10), "<br>")}</p></body></html>',
        subtype="html",
    )
    return msg

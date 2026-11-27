"""Importador de la plantilla "CRONOGRAMA DE ACTIVIDADES" (RSPO) usada hoy por los departamentos.

Hechos de la plantilla real (ver docs/analisis-excel.md):
- Hoja "Cronograma". Fila de encabezados con: #, Actividades, Evidencia esperada, Responsable,
  Fecha Inicio, Fecha Fin, Días restantes, Status, Avance Real %, Avance Esperado %, y luego una
  columna por DÍA (Gantt diario) con códigos opcionales PR / X / C.
- Fila siguiente al encabezado: marcador "DEPARTAMENTO <nombre>".
- "Fecha Inicio" de cada fila suele ser la fórmula =$J$4 (inicio del plan).
- Status manual: Sin Empezar / En Proceso / Atrasado / Completado.
- Los departamentos usan las columnas de forma distinta:
    perfil HALLAZGO_ACCION  -> "Actividades" = hallazgo, "Evidencia esperada" = acción (RH)
    perfil ACCION_EVIDENCIA -> "Actividades" = acción,   "Evidencia esperada" = evidencia (SSO)

Plantilla oficial (reglas-negocio §9): encabezados normalizados exactos (`TEMPLATE_HEADERS`, con Hallazgo opcional);
se reconoce por ellos y su mapeo es fijo. Formato de Infraestructura (fase 8): fila con todos los encabezados de
`INFRA_COLUMNS` (debajo de un encabezado agrupado); mapeo fijo por encabezado, distrito/finca/categoría/prioridad a
sus campos y filas sin fecha límite conservadas: la fecha la decide quien importa con `apply_priority_dates`.
Los históricos (RH, SSO) comparten encabezados y se distinguen por el contenido de la columna A (`detect_profile`),
que rechaza lo dudoso en vez de asumir un perfil.

Lectura acotada: el libro se lee en modo streaming (`read_only`) sin fiarse de las dimensiones declaradas por la hoja
(Excel las infla por formato). Se recorren como máximo `MAX_COLS` columnas y se deja de leer tras `EMPTY_RUN_STOP`
filas vacías seguidas; más de `MAX_ACTIONS` filas de acciones se rechaza.

El importador NUNCA escribe en BD: produce un `ImportPreview` que una persona confirma.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum
from io import BytesIO
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import column_index_from_string

from app.domain.condition import DEFAULT_WARN_DAYS, ActionDates, Status, compute_compliance, compute_condition
from app.ooxml import ZipTooLarge, check_zip_bomb


class ColumnProfile(StrEnum):
    HALLAZGO_ACCION = "hallazgo_accion"
    ACCION_EVIDENCIA = "accion_evidencia"
    INFRAESTRUCTURA = "infraestructura"


class HeaderKind(StrEnum):
    INFRA = "infra"
    TEMPLATE = "template"
    HISTORIC = "historic"


STATUS_MAP: dict[str, Status] = {
    "sin empezar": Status.PENDIENTE,
    "en proceso": Status.EN_PROGRESO,
    "completado": Status.COMPLETADA,
    "completada": Status.COMPLETADA,
    # "Atrasado" es una CONDICIÓN, no un estado: se importa como en_progreso y se recalcula.
    "atrasado": Status.EN_PROGRESO,
    # Variantes vistas en otras plantillas.
    "pendiente": Status.PENDIENTE,
    "no iniciado": Status.PENDIENTE,
    "en progreso": Status.EN_PROGRESO,
    "en curso": Status.EN_PROGRESO,
    "terminado": Status.COMPLETADA,
    "completo": Status.COMPLETADA,
    "finalizado": Status.COMPLETADA,
    "cerrado": Status.COMPLETADA,
}

HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "seq": ("#", "n°", "no", "item"),
    "col_a": ("actividades", "actividad", "hallazgo", "hallazgos"),
    "col_b": ("evidencia esperada", "evidencia", "accion", "acciones"),
    "responsible": ("responsable", "responsables"),
    "start": ("fecha inicio", "inicio"),
    "due": ("fecha fin", "fecha limite", "fecha límite", "vence"),
    "status": ("status", "estado"),
}

# Plantilla oficial: encabezados ya normalizados con `_norm` ("N°" -> "n"), en este orden.
TEMPLATE_HEADERS = ("n", "hallazgo", "accion", "evidencia", "responsable", "fecha inicio", "fecha limite", "estado")
TEMPLATE_COLUMNS = ("seq", "finding", "col_a", "col_b", "responsible", "start", "due", "status")

# Formato de Infraestructura: encabezado normalizado -> columna. Se reconoce si la fila los trae todos (en cualquier
# orden); Presupuesto, Días restantes, Avance real/esperado e Icono no se importan (el avance real es una fórmula
# del estado).
INFRA_COLUMNS = {
    "#": "seq",
    "distrito": "district",
    "finca": "farm",
    "categoria": "category",
    "actividad": "col_a",
    "responsable": "responsible",
    "prioridad": "priority",
    "fecha inicio": "start",
    "fecha fin": "due",
    "estado": "status",
}
PRIORITIES = ("alta", "media", "baja")
DEFAULT_PRIORITY_DAYS = {"alta": 30, "media": 60, "baja": 90}  # decisión del cliente, 2026-11-25 (editables)
MAX_PRIORITY_DAYS = 365
MAX_GROUPING_LEN = 100  # actions.district / farm / category / area
GROUPING_LABELS = {"district": "distrito", "farm": "finca", "category": "categoría"}

# Detección de perfil de los históricos: proporción de filas tipo hallazgo en la columna A.
HALLAZGO_MIN_RATIO = 0.7
ACCION_MAX_RATIO = 0.3

# Plantilla oficial publicada (se genera con `make template`, app/cli/build_template.py).
TEMPLATE_PATH = Path(__file__).resolve().parent / "plantilla_plan_accion.xlsx"

MAX_ACTIONS = 2000  # filas de acciones con datos
MAX_NAME_LEN = 160  # responsable: largo de responsible_aliases.alias_normalized
MAX_COLS = 1000  # dos años de columnas diarias + las fijas
HEADER_SEARCH_ROWS = 40
EMPTY_RUN_STOP = 200  # filas vacías seguidas tras las que se deja de leer (formato sin datos)
MAX_SCANNED_ROWS = 20_000  # tope de filas recorridas aunque estén intercaladas con vacías

FINDING_PATTERNS = re.compile(
    r"^(se requiere|se evidencia|se evidencian|se identific|existe|no se|el \d+ ?%|falta|ausencia)",
    re.IGNORECASE,
)
DAY_CODES = {"PR": "programado", "X": "no_ejecutado", "C": "cumplido"}


def _norm(s: Any) -> str:
    s = "" if s is None else str(s)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


normalize_name = _norm  # clave de `responsible_aliases.alias_normalized`


def _clean(s: Any) -> str | None:
    if s is None:
        return None
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s or None


def _as_date(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d-%m-%y"):
            try:
                return datetime.strptime(v.strip(), fmt).date()
            except ValueError:
                pass
    return None


_REF = re.compile(r"^=\$?([A-Z]{1,3})\$?(\d+)$")


@dataclass
class ActionDraft:
    row: int
    seq: int | None
    finding: str | None
    action_text: str | None
    expected_evidence: str | None
    responsible_raw: str | None
    responsible_user_id: int | None
    start_date: date | None
    due_date: date | None
    status: Status
    status_raw: str | None
    day_marks: dict[str, str] = field(default_factory=dict)  # fecha ISO -> código
    condition: str | None = None
    days_remaining: int | None = None
    excel_said_atrasado: bool = False
    priority: str = "media"
    district: str | None = None
    farm: str | None = None
    category: str | None = None
    area: str | None = None  # fase 8b: solo Infraestructura, el valor de su columna "Responsable"
    needs_due: bool = False  # Infraestructura sin fecha límite: la fija `apply_priority_dates`


@dataclass
class SkippedRow:
    """Fila del Excel que no se importa (p. ej. sin fecha límite). Sin textos de la fila: solo nº y motivo."""

    row: int
    reason: str


@dataclass
class ImportPreview:
    file_name: str
    sha256: str
    sheet: str
    title: str | None
    department_name: str | None
    plan_start: date | None
    plan_end: date | None
    profile: ColumnProfile
    profile_auto_detected: bool
    actions: list[ActionDraft]
    warnings: list[str]
    unresolved_responsibles: list[str]
    as_of: date
    summary: dict[str, Any]
    skipped: list[SkippedRow] = field(default_factory=list)
    template: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for k in ("plan_start", "plan_end", "as_of"):
            d[k] = d[k].isoformat() if d[k] else None
        for a in d["actions"]:
            for k in ("start_date", "due_date"):
                a[k] = a[k].isoformat() if a[k] else None
        return d


class ImportError_(ValueError):
    pass


def detect_profile(col_a_texts: list[str]) -> ColumnProfile:
    """Perfil de un Excel con encabezados históricos. Rechaza (ImportError_) lo que no encaje: nunca asume uno."""
    texts = [t for t in col_a_texts if t]
    if not texts:
        raise ImportError_("El archivo no tiene filas de acciones para importar.")
    ratio = sum(bool(FINDING_PATTERNS.match(t)) for t in texts) / len(texts)
    if ratio >= HALLAZGO_MIN_RATIO:
        return ColumnProfile.HALLAZGO_ACCION
    if ratio <= ACCION_MAX_RATIO:
        return ColumnProfile.ACCION_EVIDENCIA
    raise ImportError_(
        "No se pudo determinar si la columna 'Actividades' trae hallazgos (formato de RH) o acciones (formato de "
        "SSO): las filas mezclan ambos. Usa la plantilla oficial, que separa Hallazgo y Acción."
    )


class _Cell:
    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value


class _Grid:
    """Hoja ya leída (acotada): misma interfaz mínima que una hoja de openpyxl (`cell`, `max_row`, `max_column`)."""

    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self.rows = rows
        self.max_row = len(rows)
        self.max_column = max((len(r) for r in rows), default=0)

    def cell(self, r: int, c: int) -> _Cell:
        row = self.rows[r - 1] if 1 <= r <= len(self.rows) else ()
        return _Cell(row[c - 1] if 1 <= c <= len(row) else None)


def _blank(row: tuple[Any, ...]) -> bool:
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in row)


def _read_rows(ws: Any, limit: int | None = None) -> list[tuple[Any, ...]]:
    """Filas de una hoja en streaming, como mucho MAX_COLS columnas; para tras EMPTY_RUN_STOP vacías seguidas."""
    rows: list[tuple[Any, ...]] = []
    empty_run = 0
    for row in ws.iter_rows(max_col=MAX_COLS, values_only=True):
        row = tuple(row)
        while row and (row[-1] is None or row[-1] == ""):
            row = row[:-1]
        rows.append(row)
        if limit is not None and len(rows) >= limit:
            break
        empty_run = empty_run + 1 if _blank(row) else 0
        if empty_run >= EMPTY_RUN_STOP:
            break
        if len(rows) > MAX_SCANNED_ROWS:
            raise ImportError_(
                f"El archivo tiene demasiadas filas (se leen como máximo {MAX_SCANNED_ROWS}). Divide el plan en varios "
                "archivos."
            )
    while rows and _blank(rows[-1]):
        rows.pop()
    return rows


def _is_template_header(norm_row: list[str]) -> bool:
    return [h for h in norm_row if h] == list(TEMPLATE_HEADERS)


def _is_infra_header(norm_row: list[str]) -> bool:
    return set(INFRA_COLUMNS) <= set(norm_row)


def _find_header(rows: list[tuple[Any, ...]]) -> tuple[int, HeaderKind] | None:
    """(fila, tipo) de la fila de encabezados entre las primeras HEADER_SEARCH_ROWS.

    Infraestructura y plantilla se buscan primero en todas esas filas: el encabezado agrupado de Infraestructura
    (encima del real) trae "ACTIVIDAD" y se confundiría con los encabezados históricos."""
    normed = [[_norm(v) for v in row] for row in rows[:HEADER_SEARCH_ROWS]]
    for kind, check in ((HeaderKind.INFRA, _is_infra_header), (HeaderKind.TEMPLATE, _is_template_header)):
        for r, row in enumerate(normed, start=1):
            if check(row):
                return r, kind
    for r, row in enumerate(normed, start=1):
        if any(h in HEADER_ALIASES["col_a"] for h in row):
            return r, HeaderKind.HISTORIC
    return None


def _check_zip(data: bytes) -> None:
    """Rechaza una bomba zip antes de que openpyxl descomprima nada (app/ooxml.py, compartido con las evidencias)."""
    try:
        with zipfile.ZipFile(BytesIO(data)) as zf:
            check_zip_bomb(zf)
    except ZipTooLarge as e:
        raise ImportError_("El archivo descomprimido es demasiado grande (máx. 100 MB): no se puede importar.") from e
    except Exception as e:
        raise ImportError_("No se pudo abrir el archivo: no es un Excel .xlsx válido.") from e


def _open_workbook(data: bytes, *, data_only: bool) -> Any:
    try:
        return openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=data_only)
    except Exception as e:  # zip roto, no es un libro, XML malicioso (defusedxml)…: siempre 422, nunca 500
        raise ImportError_("No se pudo abrir el archivo: no es un Excel .xlsx válido.") from e


def _load_sheets(data: bytes) -> tuple[str, _Grid, _Grid, int, HeaderKind]:
    """Elige la hoja con la fila de encabezados y la lee acotada (fórmulas y valores)."""
    _check_zip(data)
    wb_f = _open_workbook(data, data_only=False)
    wb_v = _open_workbook(data, data_only=True)
    try:
        names = [n for n in wb_f.sheetnames if _norm(n) == "cronograma"] or wb_f.sheetnames
        for name in names:
            found = _find_header(_read_rows(wb_f[name], limit=HEADER_SEARCH_ROWS))
            if found:
                header_row, kind = found
                return name, _Grid(_read_rows(wb_f[name])), _Grid(_read_rows(wb_v[name])), header_row, kind
    except ImportError_:
        raise
    except Exception as e:
        raise ImportError_("No se pudo leer el archivo: no es un Excel .xlsx válido.") from e
    finally:
        wb_f.close()
        wb_v.close()
    raise ImportError_(
        "No se encontró la fila de encabezados: el archivo no tiene la columna 'Actividades' de los cronogramas, "
        "los encabezados de la plantilla oficial ni los del formato de Infraestructura."
    )


def _infra_fields(draft: ActionDraft, x: dict[str, Any], responsible: str | None, warnings: list[str]) -> None:
    """Prioridad, agrupadores y área de una fila de Infraestructura. "Responsable" trae áreas: además de resolverse
    por alias, se guarda como área (fase 8b). Las advertencias nunca repiten el valor de la celda."""
    prio = _norm(x.get("priority"))
    if prio in PRIORITIES:
        draft.priority = prio
    else:
        warnings.append(f"Fila {draft.row}: prioridad vacía o desconocida; se importa como media.")
    for key, label in GROUPING_LABELS.items():
        v = x.get(key)
        if v and len(v) > MAX_GROUPING_LEN:
            warnings.append(f"Fila {draft.row}: el {label} es demasiado largo; se importa sin ese dato.")
            v = None
        setattr(draft, key, v)
    if responsible and len(responsible) > MAX_GROUPING_LEN:
        warnings.append(f"Fila {draft.row}: el área (columna Responsable) es demasiado larga; se importa sin área.")
        responsible = None
    draft.area = responsible


def _set_condition(draft: ActionDraft, as_of: date, warn_days: int) -> None:
    if draft.due_date is None:
        draft.condition = draft.days_remaining = None
        return
    ad = ActionDates(status=draft.status, start_date=draft.start_date, due_date=draft.due_date)
    draft.condition = compute_condition(ad, as_of, warn_days).value
    draft.days_remaining = (draft.due_date - as_of).days if draft.status != Status.COMPLETADA else None


@dataclass(frozen=True)
class PriorityDates:
    calculated: int  # filas sin fecha que la recibieron
    capped: int  # de esas, cuántas quedaron en la fecha de finalización (hoy + días pasaba de ella)
    own_after_end: int  # filas que ya traían fecha límite y pasan de la fecha de finalización (advertencia)


def check_priority_days(days_by_priority: dict[str, int]) -> dict[str, int]:
    if set(days_by_priority) != set(PRIORITIES):
        raise ValueError("Indica los días para las prioridades alta, media y baja")
    for v in days_by_priority.values():
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= MAX_PRIORITY_DAYS:
            raise ValueError(f"Los días por prioridad deben estar entre 1 y {MAX_PRIORITY_DAYS}")
    return dict(days_by_priority)


def apply_priority_dates(
    drafts: list[ActionDraft],
    *,
    today: date,
    plan_end: date,
    days_by_priority: dict[str, int],
    warn_days: int = DEFAULT_WARN_DAYS,
) -> PriorityDates:
    """Fechas de las filas sin fecha límite (formato de Infraestructura, decisión del cliente 2026-11-25).

    Fecha límite = hoy de la planta + días de su prioridad, nunca después de `plan_end` (si pasa, queda en esa fecha).
    El inicio es hoy (el plazo corre desde hoy) salvo que la fila traiga su propio inicio, que se conserva; nunca
    después de la fecha límite. Las filas que ya traen fecha límite la conservan. Recalcula la condición de todas.
    Puro: `today` lo pasa quien llama."""
    days = check_priority_days(days_by_priority)
    calculated = capped = 0
    for d in drafts:
        if not d.needs_due:
            continue
        target = today + timedelta(days=days[d.priority])
        d.due_date = min(target, plan_end)
        d.start_date = min(d.start_date or today, d.due_date)
        calculated += 1
        capped += target > plan_end
    for d in drafts:
        _set_condition(d, today, warn_days)
    own_after_end = sum(1 for d in drafts if not d.needs_due and d.due_date and d.due_date > plan_end)
    return PriorityDates(calculated, capped, own_after_end)


def assign_sequence(seqs: list[int | None]) -> tuple[list[int], list[str]]:
    """N° de cada acción (§9, cambio de la fase 8): se conservan los del archivo (huecos incluidos) y las filas sin
    N° (o con uno no positivo) se numeran a continuación del mayor. Solo si hay N° repetidos se renumera todo 1..n.
    Las advertencias dicen cuántas, nunca valores."""
    valid = [s for s in seqs if s is not None and s > 0]
    if len(set(valid)) != len(valid):
        return list(range(1, len(seqs) + 1)), ["La columna 'N°' tiene números repetidos: se numeró 1..n."]
    missing = len(seqs) - len(valid)
    if not missing:
        return [s for s in seqs if s is not None], []
    nxt = max(valid, default=0)
    out: list[int] = []
    for s in seqs:
        if s is not None and s > 0:
            out.append(s)
        else:
            nxt += 1
            out.append(nxt)
    return out, [f"{missing} fila(s) sin N°: se numeraron a continuación del mayor."]


def parse_workbook(
    data: bytes,
    file_name: str,
    *,
    as_of: date,
    profile: ColumnProfile | None = None,
    responsible_aliases: dict[str, int] | None = None,
    warn_days: int = DEFAULT_WARN_DAYS,
) -> ImportPreview:
    aliases = {_norm(k): v for k, v in (responsible_aliases or {}).items()}
    warnings: list[str] = []
    skipped: list[SkippedRow] = []
    sheet_name, ws_f, ws_v, header_row, kind = _load_sheets(data)
    is_template, is_infra = kind == HeaderKind.TEMPLATE, kind == HeaderKind.INFRA

    def value(r: int, c: int) -> Any:
        """Valor calculado; si no hay caché y es una referencia simple (=$J$4), la resuelve."""
        v = ws_v.cell(r, c).value
        if v is not None:
            return v
        f = ws_f.cell(r, c).value
        if isinstance(f, str) and (m := _REF.match(f.replace(" ", ""))):
            return ws_v.cell(int(m.group(2)), column_index_from_string(m.group(1))).value
        return None if isinstance(f, str) and f.startswith("=") else f

    # Mapear columnas: la plantilla, por posición de sus encabezados exactos; los históricos, por texto del
    # encabezado (tolera columnas movidas).
    cols: dict[str, int] = {}
    first_day_col = None
    if is_template:
        positions = [c for c in range(1, ws_f.max_column + 1) if _norm(ws_f.cell(header_row, c).value)]
        cols = dict(zip(TEMPLATE_COLUMNS, positions, strict=True))
    elif is_infra:
        for c in range(1, ws_f.max_column + 1):
            key = INFRA_COLUMNS.get(_norm(ws_f.cell(header_row, c).value))
            if key and key not in cols:
                cols[key] = c
    else:
        for c in range(1, ws_f.max_column + 1):
            h = _norm(ws_f.cell(header_row, c).value)
            for key, names in HEADER_ALIASES.items():
                if key not in cols and h in names:
                    cols[key] = c
            if first_day_col is None and isinstance(value(header_row, c), (datetime, date)):
                first_day_col = c
    missing = [label for k, label in (("col_a", "Actividades"), ("due", "Fecha Fin")) if k not in cols]
    if missing:
        raise ImportError_(f"Faltan columnas obligatorias: {', '.join(missing)}.")
    for key, label in (("status", "Status"), ("responsible", "Responsable")):
        if key not in cols:
            warnings.append(f"No se encontró la columna '{label}'; todas las filas quedan sin ese dato.")

    # Título y fechas del encabezado.
    title = None
    plan_start = None
    for r in range(1, header_row):
        for c in range(1, min(ws_f.max_column, 20) + 1):
            t = _norm(ws_f.cell(r, c).value)
            if t.startswith("cronograma de actividades") and not title:
                title = _clean(ws_f.cell(r, c).value)
            if t == "fecha inicio" and plan_start is None:
                for cc in range(c + 1, c + 4):
                    if d := _as_date(value(r, cc)):
                        plan_start = d
                        break
            if t == "fecha fin":
                raw = ws_f.cell(r, c + 2).value or ws_f.cell(r, c + 1).value
                if isinstance(raw, str) and raw.strip():
                    warnings.append(
                        "Encabezado 'FECHA FIN' guardado como texto; se ignora y se usa la "
                        "fecha límite más lejana de las actividades."
                    )

    department_name = None
    if title and "departamento" in _norm(title):
        rest = re.split(r"(?i)departamento", title, maxsplit=1)[1]
        department_name = _clean(re.sub(r"(?i)^\s*(de|del)\s+", "", rest))

    # Fechas de la línea de tiempo diaria.
    day_cols: dict[int, date] = {}
    if first_day_col:
        for c in range(first_day_col, ws_f.max_column + 1):
            if d := _as_date(value(header_row, c)):
                day_cols[c] = d

    rows: list[dict[str, Any]] = []
    for r in range(header_row + 1, ws_f.max_row + 1):
        a = _clean(value(r, cols["col_a"]))
        seq_v = value(r, cols["seq"]) if "seq" in cols else None
        if a is None:
            if isinstance(seq_v, str) and _norm(seq_v).startswith("departamento"):
                department_name = department_name or _clean(re.sub(r"(?i)^departamento", "", seq_v))
            elif any(
                value(r, cols[k]) not in (None, "") for k in ("col_b", "finding", "responsible", "status") if k in cols
            ) or (isinstance(seq_v, (int, float))):
                label = "Acción" if is_template else "Actividad" if is_infra else "Actividades"
                skipped.append(SkippedRow(r, f"Tiene datos pero la columna '{label}' está vacía (¿celda combinada?)"))
            continue
        rows.append(
            {
                "row": r,
                "seq": seq_v,
                "a": a,
                "b": _clean(value(r, cols["col_b"])) if "col_b" in cols else None,
                "finding": _clean(value(r, cols["finding"])) if "finding" in cols else None,
                **{k: _clean(value(r, cols[k])) for k in ("district", "farm", "category", "priority") if k in cols},
            }
        )
        if len(rows) > MAX_ACTIONS:
            raise ImportError_(f"El archivo tiene más de {MAX_ACTIONS} acciones. Divide el plan en varios archivos.")

    auto = profile is None
    if is_infra:
        profile = ColumnProfile.INFRAESTRUCTURA
        if not rows:
            raise ImportError_("El archivo no tiene filas de actividades para importar.")
    elif is_template:
        profile = profile or ColumnProfile.ACCION_EVIDENCIA
        if not rows:
            raise ImportError_("La plantilla no tiene filas de acciones para importar.")
    else:
        profile = profile or detect_profile([x["a"] for x in rows])

    actions: list[ActionDraft] = []
    unresolved: set[str] = set()
    for x in rows:
        r = x["row"]
        resp = _clean(value(r, cols["responsible"])) if "responsible" in cols else None
        if resp and len(resp) > MAX_NAME_LEN:  # no cabe como alias (responsible_aliases.alias_normalized)
            warnings.append(f"Fila {r}: el nombre del responsable es demasiado largo; se importa sin responsable.")
            resp = None
        uid = aliases.get(_norm(resp)) if resp else None
        start = _as_date(value(r, cols["start"])) if "start" in cols else None
        due = _as_date(value(r, cols["due"]))
        status_raw = _clean(value(r, cols["status"])) if "status" in cols else None
        status = STATUS_MAP.get(_norm(status_raw), Status.PENDIENTE)
        if status_raw and _norm(status_raw) not in STATUS_MAP:
            warnings.append(f"Fila {r}: status desconocido; se importa como pendiente.")
        if due is None and not is_infra:
            skipped.append(SkippedRow(r, "Sin fecha límite (o no es una fecha válida)"))
            continue
        if profile == ColumnProfile.HALLAZGO_ACCION and not x["b"]:
            skipped.append(
                SkippedRow(r, "Sin acción: la columna 'Evidencia esperada' (la acción en este formato) está vacía")
            )
            continue
        if resp and uid is None:
            unresolved.add(resp)
        if status == Status.COMPLETADA:
            warnings.append(
                f"Fila {r}: marcada Completado en Excel sin evidencia ni fecha de cierre; "
                "se importa como completada sin fecha (no cuenta para 'a tiempo')."
            )
        marks = {}
        for c, d in day_cols.items():
            code = _clean(ws_f.cell(r, c).value)
            if code and code.upper() in DAY_CODES:
                marks[d.isoformat()] = DAY_CODES[code.upper()]
        seq_raw = x["seq"]
        if isinstance(seq_raw, str) and seq_raw.strip().isdigit():
            seq_raw = int(seq_raw.strip())
        seq = int(seq_raw) if isinstance(seq_raw, (int, float)) else None
        if profile == ColumnProfile.HALLAZGO_ACCION:
            finding, action_text, evidence = x["a"], x["b"], None
        else:
            finding, action_text, evidence = x["finding"], x["a"], x["b"]
        if not is_infra:  # en Infraestructura el inicio del encabezado no aplica: el plazo corre desde hoy
            start = start or plan_start
        if start and due and start > due:
            warnings.append(f"Fila {r}: la fecha de inicio es posterior a la fecha límite; se importa sin inicio.")
            start = None
        draft = ActionDraft(
            row=r,
            seq=seq,
            finding=finding,
            action_text=action_text,
            expected_evidence=evidence,
            responsible_raw=resp,
            responsible_user_id=uid,
            start_date=start,
            due_date=due,
            status=status,
            status_raw=status_raw,
            day_marks=marks,
            excel_said_atrasado=_norm(status_raw) == "atrasado",
            needs_due=due is None,
        )
        if is_infra:
            _infra_fields(draft, x, _clean(value(r, cols["responsible"])), warnings)
        _set_condition(draft, as_of, warn_days)
        actions.append(draft)

    warnings.extend(assign_sequence([a.seq for a in actions])[1])
    if profile == ColumnProfile.HALLAZGO_ACCION:
        warnings.append(
            "Perfil hallazgo→acción: 'Actividades' se tomó como HALLAZGO y 'Evidencia esperada' como "
            "ACCIÓN. La evidencia esperada queda vacía y debe definirse."
        )
    if not any(a.day_marks for a in actions) and day_cols:
        warnings.append("La línea de tiempo diaria (PR/X/C) está vacía; no se importa seguimiento diario.")

    # Inconsistencias que el Excel no detecta.
    stale = [a for a in actions if a.condition == "vencida" and _norm(a.status_raw) != "atrasado"]
    if stale:
        warnings.append(
            f"{len(stale)} actividad(es) vencidas al {as_of.isoformat()} que en Excel NO figuran como "
            f"'Atrasado' (filas {', '.join(str(a.row) for a in stale)})."
        )

    dated = [a for a in actions if a.due_date]
    comp = compute_compliance([ActionDates(a.status, a.start_date, a.due_date) for a in dated], as_of, warn_days)
    by_cond: dict[str, int] = {}
    for a in actions:
        by_cond[a.condition or "sin_fecha"] = by_cond.get(a.condition or "sin_fecha", 0) + 1
    by_status_excel: dict[str, int] = {}
    for a in actions:
        by_status_excel[a.status_raw or "(vacío)"] = by_status_excel.get(a.status_raw or "(vacío)", 0) + 1

    summary = {
        "total": len(actions),
        "por_condicion": by_cond,
        "por_status_excel": by_status_excel,
        "avance_plan": comp.avance_plan,
        "cumplimiento_a_la_fecha": comp.cumplimiento_a_la_fecha,
        "exigibles": comp.exigibles,
        "proximo_vencimiento": min(
            (a.due_date for a in dated if a.condition in ("al_dia", "por_vencer")), default=None
        ),
    }
    if summary["proximo_vencimiento"]:
        summary["proximo_vencimiento"] = summary["proximo_vencimiento"].isoformat()

    return ImportPreview(
        file_name=file_name,
        sha256=hashlib.sha256(data).hexdigest(),
        sheet=sheet_name,
        title=title,
        department_name=department_name,
        plan_start=plan_start,
        plan_end=max((a.due_date for a in dated), default=None),
        profile=profile,
        profile_auto_detected=auto,
        actions=actions,
        warnings=warnings,
        unresolved_responsibles=sorted(unresolved),
        as_of=as_of,
        summary=summary,
        skipped=skipped,
        template=is_template,
    )


def parse_file(path: str | Path, **kw: Any) -> ImportPreview:
    p = Path(path)
    return parse_workbook(p.read_bytes(), p.name, **kw)


if __name__ == "__main__":  # python -m app.importers.excel_plan archivo.xlsx [AAAA-MM-DD]
    import json
    import sys

    from app.config import plant_today

    as_of = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else plant_today()
    prev = parse_file(sys.argv[1], as_of=as_of)
    out = prev.to_dict()
    out.pop("actions")
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))

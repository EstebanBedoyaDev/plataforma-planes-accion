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

El importador NUNCA escribe en BD: produce un `ImportPreview` que una persona confirma.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from enum import StrEnum
from io import BytesIO
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import column_index_from_string

from app.domain.condition import DEFAULT_WARN_DAYS, ActionDates, Status, compute_compliance, compute_condition


class ColumnProfile(StrEnum):
    HALLAZGO_ACCION = "hallazgo_accion"
    ACCION_EVIDENCIA = "accion_evidencia"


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

FINDING_PATTERNS = re.compile(
    r"^(se requiere|se evidencia|se evidencian|se identific|existe|no se|el \d+ ?%|falta|ausencia)",
    re.IGNORECASE,
)
DAY_CODES = {"PR": "programado", "X": "no_ejecutado", "C": "cumplido"}


def _norm(s: Any) -> str:
    s = "" if s is None else str(s)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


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
    texts = [t for t in col_a_texts if t]
    if not texts:
        return ColumnProfile.ACCION_EVIDENCIA
    hits = sum(bool(FINDING_PATTERNS.match(t)) for t in texts)
    return ColumnProfile.HALLAZGO_ACCION if hits / len(texts) >= 0.5 else ColumnProfile.ACCION_EVIDENCIA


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
    try:
        wb_f = openpyxl.load_workbook(BytesIO(data), data_only=False)
        wb_v = openpyxl.load_workbook(BytesIO(data), data_only=True)
    except Exception as e:
        raise ImportError_(f"No se pudo abrir el archivo como Excel: {e}") from e

    sheet_name = next((n for n in wb_f.sheetnames if _norm(n) == "cronograma"), None)
    ws_f = ws_v = None
    header_row = None
    for name in [sheet_name] if sheet_name else wb_f.sheetnames:
        f, v = wb_f[name], wb_v[name]
        for r in range(1, min(f.max_row, 40) + 1):
            if any(_norm(c.value) in HEADER_ALIASES["col_a"] for c in f[r]):
                ws_f, ws_v, header_row, sheet_name = f, v, r, name
                break
        if header_row:
            break
    if not header_row:
        raise ImportError_("No se encontró la fila de encabezados (columna 'Actividades').")

    def value(r: int, c: int) -> Any:
        """Valor calculado; si no hay caché y es una referencia simple (=$J$4), la resuelve."""
        v = ws_v.cell(r, c).value
        if v is not None:
            return v
        f = ws_f.cell(r, c).value
        if isinstance(f, str) and (m := _REF.match(f.replace(" ", ""))):
            return ws_v.cell(int(m.group(2)), column_index_from_string(m.group(1))).value
        return None if isinstance(f, str) and f.startswith("=") else f

    # Mapear columnas por texto del encabezado (tolera columnas movidas).
    cols: dict[str, int] = {}
    first_day_col = None
    for c in range(1, ws_f.max_column + 1):
        h = _norm(ws_f.cell(header_row, c).value)
        for key, names in HEADER_ALIASES.items():
            if key not in cols and h in names:
                cols[key] = c
        if first_day_col is None and isinstance(value(header_row, c), (datetime, date)):
            first_day_col = c
    missing = [k for k in ("col_a", "due") if k not in cols]
    if missing:
        raise ImportError_(f"Faltan columnas obligatorias: {missing}")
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
                        f"Encabezado 'FECHA FIN' guardado como texto ({raw!r}); se ignora y se usa la "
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
            elif any(value(r, cols[k]) not in (None, "") for k in ("col_b", "responsible", "status") if k in cols) or (
                isinstance(seq_v, (int, float))
            ):
                warnings.append(
                    f"Fila {r}: tiene datos pero la columna 'Actividades' está vacía (¿celda combinada?); "
                    "no se importó. Revisar manualmente."
                )
            continue
        rows.append({"row": r, "seq": seq_v, "a": a, "b": _clean(value(r, cols["col_b"])) if "col_b" in cols else None})

    auto = profile is None
    profile = profile or detect_profile([x["a"] for x in rows])

    actions: list[ActionDraft] = []
    unresolved: set[str] = set()
    for x in rows:
        r = x["row"]
        resp = _clean(value(r, cols["responsible"])) if "responsible" in cols else None
        uid = aliases.get(_norm(resp)) if resp else None
        if resp and uid is None:
            unresolved.add(resp)
        start = _as_date(value(r, cols["start"])) if "start" in cols else None
        due = _as_date(value(r, cols["due"]))
        status_raw = _clean(value(r, cols["status"])) if "status" in cols else None
        status = STATUS_MAP.get(_norm(status_raw), Status.PENDIENTE)
        if status_raw and _norm(status_raw) not in STATUS_MAP:
            warnings.append(f"Fila {r}: status desconocido {status_raw!r}; se importa como pendiente.")
        if due is None:
            warnings.append(f"Fila {r}: sin fecha límite; no se puede calcular la condición.")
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
            finding, action_text, evidence = None, x["a"], x["b"]
        draft = ActionDraft(
            row=r,
            seq=seq,
            finding=finding,
            action_text=action_text,
            expected_evidence=evidence,
            responsible_raw=resp,
            responsible_user_id=uid,
            start_date=start or plan_start,
            due_date=due,
            status=status,
            status_raw=status_raw,
            day_marks=marks,
            excel_said_atrasado=_norm(status_raw) == "atrasado",
        )
        if due:
            ad = ActionDates(status=status, start_date=draft.start_date, due_date=due)
            draft.condition = compute_condition(ad, as_of, warn_days).value
            draft.days_remaining = (due - as_of).days if status != Status.COMPLETADA else None
        actions.append(draft)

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

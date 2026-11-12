"""Parser del importador con archivos sintéticos (reglas-negocio §9): detección explícita de perfil, plantilla
oficial, filas omitidas y lectura acotada. Fecha fija: nunca el reloj real."""

from datetime import date

import openpyxl.xml
import pytest

from app.domain.condition import Status
from app.importers.excel_plan import MAX_ACTIONS, MAX_NAME_LEN, ColumnProfile, ImportError_, parse_workbook
from tests.excel_builders import historic_xlsx, inflate, template_xlsx, with_xml_entity_bomb, zip_bomb

AS_OF = date(2026, 10, 11)


def _row(n, a, b="Evidencia ficticia", resp="Ana", start="2026-10-01", due="2026-12-15", status="Sin Empezar"):
    return (n, a, b, resp, start, due, None, status)


RH_ROWS = [
    _row(1, "Se evidencia que no hay registro de inducción", "Implementar formato de inducción"),
    _row(2, "No se evidencia la política publicada", "Publicar la política en cartelera"),
    _row(3, "Existe la política pero no se socializa", "Socializar la política"),
    _row(4, "Falta el programa de capacitación", "Elaborar el programa"),
]
SSO_ROWS = [
    _row(1, "Capacitación en trabajo en alturas", "Certificado de asistencia"),
    _row(2, "Inspección de extintores", "Formato de inspección"),
    _row(3, "Actualizar matriz de riesgos", "Matriz firmada"),
]


def parse(data: bytes, **kw):
    return parse_workbook(data, "x.xlsx", as_of=AS_OF, **kw)


# ---------- perfiles ----------


def test_rh_profile_detected_from_column_a():
    p = parse(historic_xlsx(RH_ROWS))
    assert p.profile == ColumnProfile.HALLAZGO_ACCION and not p.template
    assert p.actions[0].finding.startswith("Se evidencia") and p.actions[0].action_text.startswith("Implementar")
    assert p.actions[0].expected_evidence is None


def test_sso_profile_detected_from_column_a():
    p = parse(historic_xlsx(SSO_ROWS))
    assert p.profile == ColumnProfile.ACCION_EVIDENCIA
    assert p.actions[0].finding is None and p.actions[0].action_text.startswith("Capacitación")
    assert p.actions[0].expected_evidence == "Certificado de asistencia"


def test_mixed_column_a_is_rejected_instead_of_assumed():
    rows = RH_ROWS[:2] + SSO_ROWS[:2]  # 50 % hallazgos: zona dudosa
    with pytest.raises(ImportError_, match="No se pudo determinar"):
        parse(historic_xlsx(rows))


def test_no_rows_is_rejected():
    with pytest.raises(ImportError_, match="no tiene filas"):
        parse(historic_xlsx([]))


def test_missing_due_column_is_rejected():
    data = historic_xlsx(SSO_ROWS)
    import io

    wb = openpyxl.load_workbook(io.BytesIO(data))
    wb["Cronograma"]["G13"] = "Otra cosa"  # "Fecha Fin"
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ImportError_, match="Faltan columnas obligatorias: Fecha Fin"):
        parse(buf.getvalue())


def test_without_header_row_is_rejected():
    wb = openpyxl.Workbook()
    wb.active["A1"] = "cualquier cosa"
    import io

    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ImportError_, match="No se encontró la fila de encabezados"):
        parse(buf.getvalue())


# ---------- plantilla oficial ----------

TEMPLATE_ROW = (
    1,
    None,
    "Programar la capacitación",
    "Lista de asistencia",
    "Ana",
    date(2026, 10, 1),
    date(2026, 12, 1),
    "En proceso",
)


def test_template_without_finding():
    p = parse(template_xlsx([TEMPLATE_ROW]))
    assert p.template and p.profile == ColumnProfile.ACCION_EVIDENCIA
    (a,) = p.actions
    assert (a.finding, a.action_text, a.expected_evidence) == (None, "Programar la capacitación", "Lista de asistencia")
    assert a.status == Status.EN_PROGRESO and a.due_date == date(2026, 12, 1)


def test_template_with_finding():
    row = (1, "No se evidencia la capacitación anual", *TEMPLATE_ROW[2:])
    (a,) = parse(template_xlsx([row])).actions
    assert a.finding == "No se evidencia la capacitación anual" and a.action_text == "Programar la capacitación"


def test_template_mapping_ignores_column_a_content():
    """En la plantilla el perfil no se deduce: aunque las acciones parezcan hallazgos, el mapeo es fijo."""
    row = (1, None, "Se evidencia falta de orden: ordenar el almacén", None, None, None, date(2026, 12, 1), None)
    (a,) = parse(template_xlsx([row])).actions
    assert a.action_text.startswith("Se evidencia") and a.finding is None


def test_official_template_file_is_recognized_and_imported():
    from app.importers.excel_plan import TEMPLATE_PATH

    p = parse(TEMPLATE_PATH.read_bytes())
    assert p.template and len(p.actions) == 1 and p.actions[0].finding.startswith("Ejemplo")
    assert p.skipped == []


def test_empty_template_is_rejected():
    with pytest.raises(ImportError_, match="no tiene filas"):
        parse(template_xlsx([]))


# ---------- filas omitidas y advertencias ----------


def test_rows_without_due_date_are_skipped():
    rows = SSO_ROWS + [_row(4, "Revisar botiquines", resp="Pedro", due=None), _row(5, "Señalizar", due="pronto")]
    p = parse(historic_xlsx(rows))
    assert [a.seq for a in p.actions] == [1, 2, 3]
    assert [(s.row, s.reason.startswith("Sin fecha límite")) for s in p.skipped] == [(18, True), (19, True)]
    assert p.summary["total"] == 3
    assert "Pedro" not in p.unresolved_responsibles  # solo estaba en una fila omitida


def test_rh_row_without_action_is_skipped():
    rows = RH_ROWS + [_row(5, "No se evidencia el acta", b=None)]
    p = parse(historic_xlsx(rows))
    assert len(p.actions) == 4 and p.skipped[0].reason.startswith("Sin acción")


def test_start_after_due_imports_without_start():
    (a,) = parse(template_xlsx([(1, None, "X", None, None, date(2026, 12, 5), date(2026, 12, 1), None)])).actions
    assert a.start_date is None


def test_warn_days_of_department_decide_por_vencer():
    rows = [_row(1, "Capacitación", due="2026-11-01"), *SSO_ROWS[1:]]  # vence en 21 días
    assert parse(historic_xlsx(rows)).actions[0].condition == "al_dia"
    assert parse(historic_xlsx(rows), warn_days=30).actions[0].condition == "por_vencer"


# ---------- lectura acotada y archivos inválidos ----------


def test_defusedxml_is_active():
    """openpyxl usa defusedxml si está instalado (requirements.txt): sin entidades XML ni expansión."""
    assert openpyxl.xml.DEFUSEDXML is True


def test_xml_entities_are_rejected_as_invalid_excel():
    with pytest.raises(ImportError_, match="no es un Excel .xlsx válido"):
        parse(with_xml_entity_bomb(historic_xlsx(SSO_ROWS)))


@pytest.mark.parametrize("data", [b"no es un zip", b"PK\x03\x04roto", b""])
def test_corrupt_file_is_rejected(data):
    with pytest.raises(ImportError_, match="no es un Excel .xlsx válido"):
        parse(data)


def test_inflated_dimensions_with_few_rows_import_fine():
    p = parse(inflate(historic_xlsx(SSO_ROWS)))
    assert len(p.actions) == 3 and p.skipped == []


def test_more_than_max_actions_is_rejected():
    rows = [(i, None, f"Acción {i}", None, None, None, date(2026, 12, 1), None) for i in range(1, MAX_ACTIONS + 2)]
    with pytest.raises(ImportError_, match=f"más de {MAX_ACTIONS} acciones"):
        parse(template_xlsx(rows))


def test_max_actions_exactly_is_accepted():
    rows = [(i, None, f"Acción {i}", None, None, None, date(2026, 12, 1), None) for i in range(1, MAX_ACTIONS + 1)]
    assert len(parse(template_xlsx(rows)).actions) == MAX_ACTIONS


def test_zip_bomb_is_rejected_before_openpyxl():
    with pytest.raises(ImportError_, match="descomprimido es demasiado grande"):
        parse(zip_bomb(historic_xlsx(SSO_ROWS)))


def test_too_long_responsible_name_imports_without_responsible():
    long_name = "Nombre Ficticio " * 12  # > 160
    assert len(long_name.strip()) > MAX_NAME_LEN
    p = parse(historic_xlsx([_row(1, "Capacitación", resp=long_name), *SSO_ROWS[1:]]))
    assert p.actions[0].responsible_raw is None and p.unresolved_responsibles == ["Ana"]
    assert any("demasiado largo" in w for w in p.warnings)


def test_free_text_status_is_not_echoed_in_warnings():
    p = parse(historic_xlsx([_row(1, "Capacitación", status="Lo ve Rosa Ficticia"), *SSO_ROWS[1:]]))
    assert p.actions[0].status == Status.PENDIENTE
    assert not any("Rosa" in w for w in p.warnings)


# ---------- bordes de fechas (condición con today fijo y los días de aviso del departamento) ----------


def _single(due, status="Sin Empezar", warn_days=15):
    rows = [_row(1, "Capacitación", due=due, status=status), *SSO_ROWS[1:]]
    return parse(historic_xlsx(rows), warn_days=warn_days).actions[0]


def test_due_today_is_por_vencer_with_zero_days():
    a = _single(AS_OF.isoformat())
    assert (a.condition, a.days_remaining) == ("por_vencer", 0)


def test_due_yesterday_is_vencida():
    a = _single("2026-10-10")
    assert (a.condition, a.days_remaining) == ("vencida", -1)


@pytest.mark.parametrize(
    ("warn_days", "due", "expected"),
    [
        (15, "2026-10-26", "por_vencer"),  # exactamente 15 días
        (15, "2026-10-27", "al_dia"),  # 16 días
        (30, "2026-11-10", "por_vencer"),  # exactamente 30 días con el umbral del departamento
        (30, "2026-11-11", "al_dia"),
    ],
)
def test_warn_days_boundary(warn_days, due, expected):
    assert _single(due, warn_days=warn_days).condition == expected


def test_completed_in_excel_with_past_due_is_cumplida():
    """Completada importada sin fecha de cierre (§3/§4): cumplida, no vencida ni cumplida tarde."""
    a = _single("2026-09-01", status="Completado")
    assert (a.status, a.condition, a.days_remaining) == (Status.COMPLETADA, "cumplida", None)

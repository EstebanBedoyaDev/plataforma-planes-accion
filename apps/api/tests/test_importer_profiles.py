"""Parser del importador con archivos sintéticos (reglas-negocio §9): detección explícita de perfil, plantilla
oficial, filas omitidas y lectura acotada. Fecha fija: nunca el reloj real."""

from datetime import date

import openpyxl.xml
import pytest

from app.domain.condition import Status
from app.importers.excel_plan import (
    MAX_ACTIONS,
    MAX_NAME_LEN,
    ColumnProfile,
    ImportError_,
    apply_priority_dates,
    assign_sequence,
    parse_workbook,
)
from tests.excel_builders import historic_xlsx, inflate, infra_xlsx, template_xlsx, with_xml_entity_bomb, zip_bomb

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
    _row(1, "Taller ficticio de primeros auxilios", "Certificado de asistencia"),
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
    assert p.actions[0].finding is None and p.actions[0].action_text.startswith("Taller ficticio")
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


# ---------- formato de Infraestructura (fase 8) ----------

INFRA = infra_xlsx()


def test_infra_profile_detected_below_grouped_header():
    """El encabezado agrupado (con "ACTIVIDAD" y "Fecha") no se confunde con los encabezados históricos."""
    p = parse(INFRA)
    assert p.profile == ColumnProfile.INFRAESTRUCTURA and p.profile_auto_detected and not p.template
    assert len(p.actions) == 4 and p.skipped == []


def test_infra_mapping_and_ignored_columns():
    a = parse(INFRA).actions[0]
    assert (a.seq, a.district, a.farm, a.category, a.priority) == (1, "Distrito Norte", "Finca Uno", "TECHOS", "alta")
    assert (a.action_text, a.finding, a.expected_evidence) == ("Cambiar láminas del galpón", None, None)
    assert a.responsible_raw == "Área Ficticia"
    assert a.area == "Área Ficticia"  # fase 8b: "Responsable" trae áreas; también se guarda como área


def test_infra_area_cleaned_and_too_long_is_dropped_with_warning_without_value():
    rows = [
        (1, "D", "F", "C", "Algo", "  Obra   civil ", "Alta", None, None, "Sin Empezar"),
        (2, "D", "F", "C", "Otra", "Ä" * 101, "Alta", None, None, "Sin Empezar"),
        (3, "D", "F", "C", "Más", None, "Alta", None, None, "Sin Empezar"),
    ]
    p = parse(infra_xlsx(rows))
    assert [a.area for a in p.actions] == ["Obra civil", None, None]
    assert p.actions[1].responsible_raw == "Ä" * 101  # el alias se sigue resolviendo como hoy
    assert any("área" in w for w in p.warnings)
    assert not any("ÄÄ" in w for w in p.warnings)


def test_other_profiles_never_set_area():
    (a,) = parse(template_xlsx([TEMPLATE_ROW])).actions
    assert a.responsible_raw == "Ana" and a.area is None
    p = parse(historic_xlsx([_row(1, "Inspección", resp="Área X")]))
    assert p.actions and all(a.responsible_raw == "Área X" and a.area is None for a in p.actions)


def test_infra_statuses_and_priorities():
    acts = parse(INFRA).actions
    assert [a.status for a in acts] == [Status.PENDIENTE, Status.EN_PROGRESO, Status.EN_PROGRESO, Status.COMPLETADA]
    assert [a.priority for a in acts] == ["alta", "media", "baja", "alta"]


def test_infra_rows_without_due_date_are_kept_pending_a_date():
    acts = parse(INFRA).actions
    assert [a.needs_due for a in acts] == [True, True, True, False]
    assert all(a.due_date is None and a.condition is None for a in acts[:3])
    assert acts[3].due_date == date(2026, 11, 15) and acts[3].start_date == date(2026, 10, 1)


def test_infra_unknown_priority_is_media_with_warning_without_value():
    rows = [(1, "D", "F", "C", "Algo", "Área", "Urgentísima nota privada", None, None, "Sin Empezar")]
    p = parse(infra_xlsx(rows))
    assert p.actions[0].priority == "media"
    assert any("prioridad" in w for w in p.warnings)
    assert not any("nota privada" in w for w in p.warnings)


def test_infra_too_long_grouping_value_is_dropped_with_warning():
    rows = [(1, "D" * 101, "F", "C", "Algo", "Área", "Alta", None, None, "Sin Empezar")]
    p = parse(infra_xlsx(rows))
    assert p.actions[0].district is None
    assert any("distrito" in w.lower() for w in p.warnings)


def test_historic_rows_without_due_still_skipped():
    """Las fechas por prioridad son solo del formato de Infraestructura: los demás perfiles no cambian."""
    p = parse(historic_xlsx([_row(1, "Inspección", due=None)]))
    assert p.actions == [] and len(p.skipped) == 1


# ---------- fechas por prioridad (decisión del cliente, 2026-11-25) ----------

DAYS = {"alta": 30, "media": 60, "baja": 90}
TODAY = date(2026, 11, 25)


def test_priority_dates_from_today_capped_at_plan_end():
    acts = parse(INFRA).actions
    r = apply_priority_dates(acts, today=TODAY, plan_end=date(2027, 1, 22), days_by_priority=DAYS)
    assert [a.due_date for a in acts[:3]] == [date(2026, 12, 25), date(2027, 1, 22), date(2027, 1, 22)]
    assert all(a.start_date == TODAY for a in acts[:3])  # el plazo corre desde hoy
    assert acts[3].due_date == date(2026, 11, 15)  # la que trae fecha la conserva
    assert (r.calculated, r.capped, r.own_after_end) == (3, 2, 0)


def test_priority_dates_exactly_on_plan_end_is_not_capped():
    acts = parse(INFRA).actions
    r = apply_priority_dates(acts, today=TODAY, plan_end=date(2026, 12, 25), days_by_priority=DAYS)
    assert acts[0].due_date == date(2026, 12, 25)
    assert r.capped == 2


def test_priority_dates_count_own_dates_after_plan_end():
    acts = parse(INFRA).actions
    r = apply_priority_dates(acts, today=TODAY, plan_end=date(2026, 11, 1), days_by_priority=DAYS)
    assert r.own_after_end == 1
    assert acts[3].due_date == date(2026, 11, 15)  # se conserva (con advertencia)
    # plan que ya terminó: todas quedan en su fecha de finalización
    assert {a.due_date for a in acts[:3]} == {date(2026, 11, 1)}
    assert all(a.start_date == date(2026, 11, 1) for a in acts[:3])  # el inicio nunca pasa de la fecha límite


def test_priority_dates_recompute_condition():
    acts = parse(INFRA).actions
    apply_priority_dates(acts, today=TODAY, plan_end=date(2027, 1, 22), days_by_priority=DAYS, warn_days=15)
    assert [a.condition for a in acts[:3]] == ["al_dia", "al_dia", "al_dia"]
    assert acts[0].days_remaining == 30


@pytest.mark.parametrize("bad", [{"alta": 0, "media": 60, "baja": 90}, {"alta": 30, "media": 60}])
def test_priority_days_must_be_complete_and_positive(bad):
    with pytest.raises(ValueError):
        apply_priority_dates(parse(INFRA).actions, today=TODAY, plan_end=date(2027, 1, 22), days_by_priority=bad)


# ---------- numeración (§9, cambio de la fase 8) ----------


@pytest.mark.parametrize(
    ("seqs", "expected", "warned"),
    [
        ([1, 2, 3], [1, 2, 3], False),
        ([1, 5, 9], [1, 5, 9], False),  # los huecos se respetan
        ([3, None, 1, None], [3, 4, 1, 5], True),  # sin N°: a continuación del mayor
        ([None, None], [1, 2], True),
        ([1, 2, 2], [1, 2, 3], True),  # repetidos: se renumera todo
        ([0, 2], [3, 2], True),  # no positivo = sin N°
    ],
)
def test_assign_sequence(seqs, expected, warned):
    got, warnings = assign_sequence(seqs)
    assert got == expected
    assert bool(warnings) is warned


def test_assign_sequence_warning_counts_without_values():
    _, warnings = assign_sequence([7, None, None])
    assert warnings == ["2 fila(s) sin N°: se numeraron a continuación del mayor."]


def test_priority_dates_keep_own_start_of_the_row():
    """Decisión de la fase 8: si la fila trae inicio (y no fecha límite), el inicio se conserva."""
    rows = [(1, "D", "F", "C", "Algo", "Área", "Alta", "2026-11-01", None, "Sin Empezar")]
    acts = parse(infra_xlsx(rows)).actions
    apply_priority_dates(acts, today=TODAY, plan_end=date(2027, 1, 22), days_by_priority=DAYS)
    assert (acts[0].start_date, acts[0].due_date) == (date(2026, 11, 1), date(2026, 12, 25))

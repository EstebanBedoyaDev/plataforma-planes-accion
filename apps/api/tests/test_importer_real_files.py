"""Pruebas contra los Excel REALES del cliente (tests/fixtures/real/, fuera de git).

Si los archivos no están, las pruebas se omiten. Antes de subir fixtures a un repo
compartido, anonimizarlas (nombres de responsables).
"""

from datetime import date
from pathlib import Path

import pytest

from app.domain.condition import Status
from app.importers.excel_plan import ColumnProfile, parse_file

FIX = Path(__file__).parent / "fixtures" / "real"
RH, SSO = FIX / "RH.xlsx", FIX / "SSO.xlsx"
AS_OF = date(2026, 10, 11)

pytestmark = [
    pytest.mark.skipif(not (RH.exists() and SSO.exists()), reason="sin fixtures reales"),
    pytest.mark.filterwarnings("ignore:Data Validation extension"),
]


def _assert_single_responsible(p) -> str:
    """Estructura de responsables sin escribir nombres reales: uno por archivo, en cada fila, normalizado."""
    names = {a.responsible_raw for a in p.actions}
    assert all(a.responsible_raw for a in p.actions)
    assert len(names) == 1
    assert p.unresolved_responsibles == sorted(names)
    (name,) = names
    assert name == name.strip() and "  " not in name
    return name


def _assert_department_detected(p) -> None:
    """El archivo sugiere un departamento (sin escribir cuál): texto normalizado, no vacío."""
    name = p.department_name
    assert name and name == name.strip() and "  " not in name


def test_rh_structure():
    p = parse_file(RH, as_of=AS_OF)
    _assert_department_detected(p)
    assert len(p.actions) == 20
    assert [a.seq for a in p.actions] == list(range(1, 21))
    assert p.plan_start == date(2026, 9, 17)
    assert p.plan_end == date(2026, 12, 31)
    # RH escribe el hallazgo en "Actividades" y la acción en "Evidencia esperada".
    assert p.profile == ColumnProfile.HALLAZGO_ACCION and p.profile_auto_detected
    assert all(a.finding and a.action_text for a in p.actions)
    assert all(a.expected_evidence is None for a in p.actions)
    assert all(a.start_date == date(2026, 9, 17) for a in p.actions)  # =$J$4 resuelto
    _assert_single_responsible(p)  # en el Excel viene con espacio final; el parseo lo normaliza


def test_rh_detects_stale_status():
    p = parse_file(RH, as_of=AS_OF)
    a17 = next(a for a in p.actions if a.seq == 17)
    assert a17.status == Status.EN_PROGRESO and a17.due_date == date(2026, 9, 30)
    assert a17.condition == "vencida" and a17.days_remaining == -11
    assert p.summary["por_condicion"] == {"al_dia": 19, "vencida": 1}


def test_sso_structure_and_overdue():
    p = parse_file(SSO, as_of=AS_OF)
    _assert_department_detected(p)
    assert len(p.actions) == 23
    assert p.profile == ColumnProfile.ACCION_EVIDENCIA
    # SSO escribe la acción en "Actividades" y la evidencia en "Evidencia esperada"; sin hallazgo.
    assert all(a.action_text and a.expected_evidence and a.finding is None for a in p.actions)
    vencidas = sorted(a.seq for a in p.actions if a.condition == "vencida")
    assert vencidas == [1, 5, 6, 7, 15, 18, 19, 20, 23]
    assert all(a.status == Status.PENDIENTE for a in p.actions)
    assert any("9 actividad(es) vencidas" in w for w in p.warnings)
    assert p.summary["proximo_vencimiento"] == "2026-10-15"
    _assert_single_responsible(p)


@pytest.mark.parametrize("variant", [str, lambda n: f"  {n.upper()} "])
def test_alias_resolution(variant):
    name = _assert_single_responsible(parse_file(SSO, as_of=AS_OF))
    p = parse_file(SSO, as_of=AS_OF, responsible_aliases={variant(name): 7})
    assert p.unresolved_responsibles == []
    assert {a.responsible_user_id for a in p.actions} == {7}


def test_profile_override():
    """Forzar el perfil cambia el mapeo: la columna A pasa a ser el hallazgo (se compara con el propio parseo)."""
    auto = parse_file(SSO, as_of=AS_OF)
    p = parse_file(SSO, as_of=AS_OF, profile=ColumnProfile.HALLAZGO_ACCION)
    assert p.profile == ColumnProfile.HALLAZGO_ACCION and not p.profile_auto_detected
    assert [a.finding for a in p.actions] == [a.action_text for a in auto.actions]
    assert all(a.expected_evidence is None for a in p.actions)


def test_header_text_date_bug_reported():
    p = parse_file(RH, as_of=AS_OF)
    assert any("FECHA FIN" in w for w in p.warnings)


INFRA = FIX / "INFRAESTRUCTURA.xlsx"


@pytest.mark.skipif(not INFRA.exists(), reason="sin fixture real de Infraestructura")
def test_infra_structure_without_real_values():
    """Solo perfil, conteos y estructura (fase 8): ningún nombre ni texto del archivo en las aserciones."""
    from collections import Counter

    from app.importers.excel_plan import apply_priority_dates, assign_sequence

    p = parse_file(INFRA, as_of=date(2026, 11, 25))
    assert p.profile == ColumnProfile.INFRAESTRUCTURA and p.skipped == []
    assert len(p.actions) == 166 and sum(a.needs_due for a in p.actions) == 164
    assert Counter(a.priority for a in p.actions) == {"alta": 96, "media": 55, "baja": 15}
    assert Counter(a.status for a in p.actions) == {
        Status.PENDIENTE: 151,
        Status.COMPLETADA: 12,
        Status.EN_PROGRESO: 3,  # "En Proceso" y "Atrasado" (condición, no estado)
    }
    assert all(a.district and a.farm and a.category and a.responsible_raw for a in p.actions)
    assert all(a.area == a.responsible_raw for a in p.actions)  # fase 8b: "Responsable" trae áreas
    assert len({a.area for a in p.actions}) == 2  # archivo corregido (sin la variante mal escrita)
    assert len(p.unresolved_responsibles) == 2  # áreas, no personas: se resuelven con alias
    seqs, warnings = assign_sequence([a.seq for a in p.actions])
    assert len(set(seqs)) == 166 and len(warnings) == 1  # una fila sin N°: a continuación del mayor
    r = apply_priority_dates(
        p.actions,
        today=date(2026, 11, 25),
        plan_end=date(2027, 1, 22),
        days_by_priority={"alta": 30, "media": 60, "baja": 90},
    )
    assert (r.calculated, r.own_after_end) == (164, 0)
    assert all(a.due_date <= date(2027, 1, 22) for a in p.actions if a.needs_due)

"""Cuestionario CUM-FOR-RSPO-01 v4.0 (reglas-negocio §11.5–§11.6): plantilla, aplicabilidad, respuestas y estado.

Puro, sin BD. Fechas fijas.
"""

from datetime import date, timedelta

import pytest

from app.domain import contractor_questionnaire as q
from app.domain.contractors import Scope, Topic

TODAY = date(2026, 12, 7)
GENERAL = q.Ficha(workers_assigned=5, activity_scope=Scope.SERVICIO_GENERAL)


def keys(ficha: q.Ficha, result: q.Applies) -> set[str]:
    return {r.key for r in q.TEMPLATE.requirements if q.applicable(r, ficha) is result}


# ---------- plantilla ----------


def test_template_identity_and_cap():
    assert (q.TEMPLATE.code, q.TEMPLATE.version) == ("CUM-FOR-RSPO-01", "4.0")
    assert q.TEMPLATE.commitment_cap == date(2027, 12, 31)


def test_template_v4_is_frozen():
    """Cambiar la v4 (textos, temas, reglas o claves) rompe esta huella: una plantilla nueva es otra versión."""
    assert q.fingerprint(q.TEMPLATE) == q.V4_FINGERPRINT


def test_keys_and_short_names_are_unique_and_short():
    reqs = q.TEMPLATE.requirements
    assert len({r.key for r in reqs}) == len(reqs)
    assert len({r.short_name for r in reqs}) == len(reqs)
    assert all(len(r.short_name) <= 60 for r in reqs)


def test_topics_follow_sections():
    expected = {
        1: Topic.LEGAL,
        2: Topic.LABORAL,
        3: Topic.SSO,
        4: Topic.AMBIENTAL,
        5: Topic.TRAZABILIDAD,
        6: Topic.LEGAL,
    }
    assert all(r.topic is expected[r.section] for r in q.TEMPLATE.requirements)


def test_the_declaration_only_admits_yes_with_a_file():
    [decl] = [r for r in q.TEMPLATE.requirements if r.section == 6]
    assert decl.answers == frozenset({q.Answer.SI}) and decl.file_required


# ---------- aplicabilidad ----------


@pytest.mark.parametrize(("workers", "total"), [(0, 29), (9, 29), (10, 28), (250, 28)])
def test_how_many_apply_for_a_general_service(workers, total):
    ficha = q.Ficha(workers_assigned=workers, activity_scope=Scope.SERVICIO_GENERAL)
    assert len(keys(ficha, q.Applies.YES)) == total
    assert keys(ficha, q.Applies.UNKNOWN) == set()


@pytest.mark.parametrize("scope", [Scope.CADENA_SUMINISTRO, Scope.CULTIVO_EXTRACTORA])
def test_traceability_applies_to_supply_chain_and_cultivation(scope):
    ficha = q.Ficha(workers_assigned=5, activity_scope=scope)
    applies = keys(ficha, q.Applies.YES)
    assert len(applies) == 29 + 7
    assert {r.key for r in q.TEMPLATE.requirements if r.topic is Topic.TRAZABILIDAD} <= applies


def test_sso_branch_below_and_from_ten():
    below = keys(q.Ficha(workers_assigned=9, activity_scope=Scope.SERVICIO_GENERAL), q.Applies.YES)
    ten = keys(q.Ficha(workers_assigned=10, activity_scope=Scope.SERVICIO_GENERAL), q.Applies.YES)
    assert {"sso.plan_prevencion", "sso.monitor", "sso.registro_monitor"} <= below
    assert not {"sso.plan_sso", "sso.comite_bipartito"} & below
    assert {"sso.plan_sso", "sso.comite_bipartito"} <= ten
    assert not {"sso.plan_prevencion", "sso.monitor", "sso.registro_monitor"} & ten


def test_missing_data_leaves_requirements_undetermined():
    unknown = keys(q.Ficha(workers_assigned=None, activity_scope=None), q.Applies.UNKNOWN)
    assert len(unknown) == 5 + 7  # las dos ramas de SSO y la trazabilidad
    assert keys(q.Ficha(workers_assigned=3, activity_scope=None), q.Applies.UNKNOWN) == {
        r.key for r in q.TEMPLATE.requirements if r.topic is Topic.TRAZABILIDAD
    }


# ---------- respuestas ----------


def req(key: str) -> q.Requirement:
    return q.TEMPLATE.by_key[key]


@pytest.mark.parametrize(
    ("commitment", "ok"),
    [(date(2026, 12, 6), False), (TODAY, True), (date(2027, 12, 31), True), (date(2028, 1, 1), False), (None, False)],
)
def test_no_needs_a_commitment_date_from_today_to_the_cap(commitment, ok):
    if ok:
        assert q.validate_no(req("legal.rtu"), commitment, today=TODAY) == commitment
    else:
        with pytest.raises(q.AnswerError):
            q.validate_no(req("legal.rtu"), commitment, today=TODAY)


@pytest.mark.parametrize(("note", "ok"), [("", False), ("   ", False), ("x" * 501, False), (" No aplica. ", True)])
def test_na_needs_an_explanation(note, ok):
    if ok:
        assert q.validate_note(req("legal.licencia_operacion"), q.Answer.NA, note) == "No aplica."
    else:
        with pytest.raises(q.AnswerError):
            q.validate_note(req("legal.licencia_operacion"), q.Answer.NA, note)


def test_yes_without_a_file_needs_an_observation():
    assert q.validate_note(req("legal.verificaciones"), q.Answer.SI, " Acepta por contrato ") == "Acepta por contrato"
    for bad in ("", "  ", "x" * 501, None):
        with pytest.raises(q.AnswerError):
            q.validate_note(req("legal.verificaciones"), q.Answer.SI, bad)


def test_the_declaration_never_goes_without_a_file_nor_with_no_or_na():
    decl = req("legal.declaracion")
    with pytest.raises(q.AnswerError):
        q.validate_note(decl, q.Answer.SI, "La firmó")
    with pytest.raises(q.AnswerError):
        q.validate_no(decl, TODAY, today=TODAY)
    with pytest.raises(q.AnswerError):
        q.validate_note(decl, q.Answer.NA, "Motivo")


def test_errors_never_echo_the_value():
    with pytest.raises(q.AnswerError) as e:
        q.validate_note(req("legal.licencia_operacion"), q.Answer.NA, "secreto" + "x" * 600)
    assert "secreto" not in str(e.value)


# ---------- estado ----------


def answers(ficha: q.Ficha, **over: q.State) -> dict[str, q.State]:
    out = {k: q.State(q.Answer.SI, q.Review.ACEPTADO) for k in keys(ficha, q.Applies.YES)}
    out.update(over)
    return out


COMPLETE_FICHA = q.Ficha(
    workers_assigned=5,
    activity_scope=Scope.SERVICIO_GENERAL,
    legal_name="Empresa Ficticia, S.A.",
    tax_id="123",
    legal_representative="Representante Ficticio",
    risk_level="medio",
)


def test_everything_checked_is_complete():
    r = q.evaluate(COMPLETE_FICHA, answers(COMPLETE_FICHA))
    assert (r.status, r.checked, r.total) == (q.Status.COMPLETO, 29, 29)


def test_an_accepted_no_means_commitments():
    st = answers(COMPLETE_FICHA, **{"sso.matriz_peligros": q.State(q.Answer.NO, q.Review.ACEPTADO)})
    assert q.evaluate(COMPLETE_FICHA, st).status is q.Status.CON_COMPROMISOS


@pytest.mark.parametrize("review", [q.Review.POR_REVISAR, q.Review.RECHAZADO])
def test_not_accepted_yet_is_pending(review):
    st = answers(COMPLETE_FICHA, **{"legal.rtu": q.State(q.Answer.SI, review)})
    r = q.evaluate(COMPLETE_FICHA, st)
    assert (r.status, r.checked) == (q.Status.PENDIENTE, 28)
    assert "Constancia RTU" in r.missing


def test_missing_ficha_data_keeps_it_pending():
    ficha = q.Ficha(workers_assigned=5, activity_scope=Scope.SERVICIO_GENERAL)
    r = q.evaluate(ficha, answers(ficha))
    assert r.status is q.Status.PENDIENTE and r.checked == r.total
    assert r.missing_ficha == ["Razón social", "NIT", "Representante legal", "Nivel de riesgo"]


def test_undetermined_requirements_keep_it_pending_and_say_which_datum():
    ficha = q.Ficha(
        workers_assigned=None,
        activity_scope=Scope.SERVICIO_GENERAL,
        legal_name="E",
        tax_id="1",
        legal_representative="R",
        risk_level="alto",
    )
    r = q.evaluate(ficha, answers(ficha))
    assert r.status is q.Status.PENDIENTE
    assert r.missing_ficha == ["Trabajadores asignados al servicio"]
    assert r.total == 26  # sin las 3 de la rama «menos de 10» (las de 10 o más tampoco aplican: sin determinar)


def test_answers_that_no_longer_apply_do_not_count():
    st = answers(COMPLETE_FICHA, **{"traza.origen_rff": q.State(q.Answer.NO, q.Review.ACEPTADO)})
    r = q.evaluate(COMPLETE_FICHA, st)
    assert (r.status, r.total) == (q.Status.COMPLETO, 29)


def test_missing_lists_unanswered_and_rejected_in_template_order():
    st = answers(COMPLETE_FICHA)
    del st["legal.escritura"]
    st["laboral.trabajo_infantil"] = q.State(q.Answer.SI, q.Review.RECHAZADO)
    st["legal.rtu"] = q.State(q.Answer.SI, q.Review.POR_REVISAR)
    r = q.evaluate(COMPLETE_FICHA, st)
    assert r.to_request == ["Escritura constitutiva", "Política de trabajo infantil"]  # lo por revisar no se pide


# ---------- etapa 2: reabrir y vencimientos (2026-12-08) ----------

DAY2 = date(2026, 12, 8)


def test_reopened_counts_as_missing_and_is_requested():
    st = answers(COMPLETE_FICHA, **{"legal.rtu": q.State(q.Answer.SI, q.Review.REABIERTA)})
    r = q.evaluate(COMPLETE_FICHA, st, today=DAY2)
    assert (r.status, r.checked) == (q.Status.PENDIENTE, 28)
    assert r.to_request == ["Constancia RTU"]


@pytest.mark.parametrize(
    "expires,expiry",
    [
        (DAY2 - timedelta(days=1), q.Expiry.VENCIDO),
        (DAY2, q.Expiry.VENCE_PRONTO),  # el día del vencimiento aún vale
        (DAY2 + timedelta(days=30), q.Expiry.VENCE_PRONTO),
        (DAY2 + timedelta(days=31), None),
        (None, None),
    ],
)
def test_expiry_of_edges(expires, expiry):
    assert q.expiry_of(expires, DAY2) is expiry


def test_expired_accepted_document_counts_as_missing():
    st = answers(COMPLETE_FICHA, **{"legal.rtu": q.State(q.Answer.SI, q.Review.ACEPTADO, DAY2 - timedelta(days=1))})
    r = q.evaluate(COMPLETE_FICHA, st, today=DAY2)
    assert (r.status, r.checked) == (q.Status.PENDIENTE, 28)
    assert r.expired == ["Constancia RTU"] and r.to_request == ["Constancia RTU"] and "Constancia RTU" in r.missing


def test_expiring_soon_still_counts_and_is_listed():
    st = answers(COMPLETE_FICHA, **{"legal.rtu": q.State(q.Answer.SI, q.Review.ACEPTADO, DAY2 + timedelta(days=10))})
    r = q.evaluate(COMPLETE_FICHA, st, today=DAY2)
    assert (r.status, r.checked, r.expiring, r.expired) == (q.Status.COMPLETO, 29, ["Constancia RTU"], [])


def test_expiry_ignored_without_today_and_when_not_accepted():
    st = answers(COMPLETE_FICHA, **{"legal.rtu": q.State(q.Answer.SI, q.Review.POR_REVISAR, DAY2 - timedelta(days=5))})
    r = q.evaluate(COMPLETE_FICHA, st, today=DAY2)
    assert r.expired == [] and r.expiring == []
    st = answers(COMPLETE_FICHA, **{"legal.rtu": q.State(q.Answer.SI, q.Review.ACEPTADO, DAY2 - timedelta(days=5))})
    assert q.evaluate(COMPLETE_FICHA, st).status is q.Status.COMPLETO


def test_validate_expiry():
    assert q.validate_expiry(None, today=DAY2) is None
    assert q.validate_expiry(DAY2, today=DAY2) == DAY2
    with pytest.raises(q.AnswerError, match="anterior a hoy"):
        q.validate_expiry(DAY2 - timedelta(days=1), today=DAY2)
    with pytest.raises(q.AnswerError):
        q.validate_expiry(date(2100, 1, 1), today=DAY2)

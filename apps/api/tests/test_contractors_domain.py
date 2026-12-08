"""Ficha del contratista (reglas-negocio §11): validaciones puras."""

import pytest

from app.domain.contractors import (
    MAX_WORKERS,
    Category,
    ContractorRuleError,
    category_from_label,
    clean_categories,
    clean_text,
    clean_workers,
    normalize_key,
)


@pytest.mark.parametrize(
    ("raw", "expected"), [(None, None), ("", None), ("   ", None), ("  Finca  La\tUno ", "Finca La Uno")]
)
def test_text_is_trimmed_and_empty_means_no_data(raw, expected):
    assert clean_text(raw, "farm") == expected


def test_text_over_the_limit_is_rejected_without_the_value():
    assert clean_text("x" * 100, "farm") == "x" * 100
    with pytest.raises(ContractorRuleError) as e:
        clean_text("secreto" + "x" * 100, "farm")
    assert "secreto" not in str(e.value)
    assert "100" in str(e.value)


@pytest.mark.parametrize("value", [None, 0, 9, 10, MAX_WORKERS])
def test_workers_accepts_zero_to_max(value):
    assert clean_workers(value) == value


@pytest.mark.parametrize("value", [-1, MAX_WORKERS + 1, True, 3.5, "9"])
def test_workers_rejects_the_rest(value):
    with pytest.raises(ContractorRuleError):
        clean_workers(value)


def test_categories_at_least_one_without_repeats_in_declared_order():
    assert clean_categories(["riego", "maquinaria", "riego"]) == [Category.MAQUINARIA, Category.RIEGO]
    with pytest.raises(ContractorRuleError):
        clean_categories([])
    with pytest.raises(ContractorRuleError):
        clean_categories(["otra"])


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Transporte de Fruta", Category.TRANSPORTE_FRUTA),
        ("  transporte   de fruta ", Category.TRANSPORTE_FRUTA),
        ("COMEDORES", Category.COMEDORES),
        ("Maquinária", Category.MAQUINARIA),
        ("Jardinería", None),
        (None, None),
    ],
)
def test_category_from_the_excel_label(label, expected):
    assert category_from_label(label) is expected


def test_company_key_ignores_accents_case_and_spaces():
    assert normalize_key("  Transportes  Quimérico S.A. ") == normalize_key("TRANSPORTES QUIMERICO s.a.")

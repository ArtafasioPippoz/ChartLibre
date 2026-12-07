"""ChartLibre against the Python reference (scipy, statsmodels) on the cases of dev/tests/reference/cases.

Every number agrees to at least 10 digits (or the case's min_digits), except those whose case says why the
programs differ; the same cases
are what JMP is run on (dev/tools/compare_results.py).
"""
from __future__ import annotations

import pytest

from dev.tools import compare_results as cr

CASES = cr.case_paths()


def test_there_are_cases_and_each_names_its_numbers_in_both_programs() -> None:
    assert len(CASES) >= 3
    for path in CASES:
        case = cr.load_case(path)
        assert case["analysis"] in cr.CHARTLIBRE and case["analysis"] in cr.PYTHON_REFERENCE
        for number in case["numbers"]:
            assert number["name"] and number["chartlibre"] and number["jmp"]
        assert set(case["differences"]) <= set(cr.number_names(case))


@pytest.mark.filterwarnings("ignore")
@pytest.mark.parametrize("path", CASES, ids=[path.stem for path in CASES])
def test_chartlibre_agrees_with_the_python_reference(path) -> None:
    case = cr.load_case(path)
    for row in cr.compare(case):
        if row["difference"]:
            continue
        assert row["digits"] >= case.get("min_digits", 10), f"{row['name']}: {row['chartlibre']} against {row['other']}"


def test_a_declared_difference_is_reported_with_its_reason() -> None:
    case = cr.load_case(cr.CASES_DIR / "distribution_body_mass.json")
    row = next(row for row in cr.compare(case) if row["name"] == "Quartile 75%")
    assert row["digits"] < 5 and "(n+1)p" in row["difference"]


def test_a_program_not_run_yet_gives_no_values() -> None:
    case = cr.load_case(CASES[0])
    assert all(row["other"] is None and row["digits"] is None for row in cr.compare(case, "nobody"))

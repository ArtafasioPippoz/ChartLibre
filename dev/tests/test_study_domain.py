"""The domain a function study reports: of the function, not of the interval studied."""
from __future__ import annotations

import pytest

from app.analysis import symbolic_calculus as symbolic
from app.data_operations.calculus_report import _readable_domain


@pytest.mark.parametrize(("formula", "domain"), [
    ("x*exp(1/x)", "(−∞, 0) ∪ (0, ∞)"),
    ("log(x**2 - 4*x + 3)", "(−∞, 1) ∪ (3, ∞)"),
    ("sqrt(x - 1)", "[1, ∞)"),
    ("sqrt(4 - x**2)", "[-2, 2]"),
    ("Abs(x)*exp(-x)", "ℝ"),
    ("1/(x**2 - 4)", "(−∞, -2) ∪ (-2, 2) ∪ (2, ∞)"),
])
def test_the_domain_is_the_functions_whatever_the_interval(formula: str, domain: str) -> None:
    study = symbolic.study(formula, (), {}, -6.0, 6.0)
    assert _readable_domain(study.domain) == domain


@pytest.mark.parametrize("formula", ["tan(x)", "sqrt(sin(x))", "1/sin(x)"])
def test_a_periodic_domain_says_it_is_only_the_intervals(formula: str) -> None:
    study = symbolic.study(formula, (), {}, -6.0, 6.0)
    text = _readable_domain(study.domain)
    assert text.endswith("(in the interval studied)") and "∪" in text and "-6" in text  # the left periods too

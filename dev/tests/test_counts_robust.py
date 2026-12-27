"""Negative binomial and zero-inflated counts (Fit Model), M-estimator and quantile regression."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import linear_model as lm
from app.analysis.regression import KIND_QUANTILE, KIND_RLM, RegressionSettings, fit_regression


def _counts(extra_zeros: float = 0.0, n: int = 3000) -> pd.DataFrame:
    """log(mean) = 1 + 0.5 dose, negative binomial with alpha = 0.5."""
    rng = np.random.default_rng(6)
    dose = rng.uniform(-1, 1, n)
    mean = np.exp(1.0 + 0.5 * dose)
    count = rng.poisson(rng.gamma(2.0, mean / 2.0))
    count[rng.random(n) < extra_zeros] = 0
    return pd.DataFrame({"dose": dose, "count": count})


@pytest.mark.parametrize("family, extra", [("negbin", 0.0), ("zinb", 0.3)])
def test_the_counts_coefficients_are_recovered(family: str, extra: float) -> None:
    spec = lm.ModelSpec([lm.Factor("dose", low=-1, high=1)], ["count"], [("dose",)], personality="glm", family=family)
    fit = lm.fit_models(_counts(extra), spec)[0]
    values = dict(zip(fit.estimates["Term"], fit.estimates["Estimate"]))
    assert values["Intercept"] == pytest.approx(1.0, abs=0.08)
    assert values["dose"] == pytest.approx(0.5, abs=0.08)
    assert fit.summary["Dispersion (alpha)"] == pytest.approx(0.5, abs=0.15)
    assert fit.summary["AIC"] < fit.summary["AIC of a Poisson fit"]
    if extra:
        assert fit.summary["Share of extra zeros"] == pytest.approx(0.3, abs=0.05)


def test_zero_inflated_poisson_finds_the_extra_zeros() -> None:
    rng = np.random.default_rng(1)
    count = rng.poisson(4.0, 2000)
    count[rng.random(2000) < 0.25] = 0
    frame = pd.DataFrame({"x": rng.uniform(size=2000), "count": count})
    spec = lm.ModelSpec([lm.Factor("x")], ["count"], [("x",)], personality="glm", family="zip")
    fit = lm.fit_models(frame, spec)[0]
    assert fit.summary["Share of extra zeros"] == pytest.approx(0.25, abs=0.04)


def test_counts_must_be_whole() -> None:
    spec = lm.ModelSpec([lm.Factor("dose")], ["dose"], [("dose",)], personality="glm", family="negbin")
    with pytest.raises(ValueError, match="count"):
        lm.fit_models(_counts(), spec)


@pytest.mark.parametrize("kind", [KIND_RLM, KIND_QUANTILE])
def test_a_line_with_outliers_is_recovered(kind: str) -> None:
    rng = np.random.default_rng(3)
    x = np.linspace(0, 10, 100)
    y = 2.0 * x + 1.0 + rng.normal(0, 0.2, 100)
    y[::10] += 30.0
    fitted = fit_regression(kind, x, y, RegressionSettings())
    assert fitted.details["slope"] == pytest.approx(2.0, abs=0.05)
    assert fitted.details["intercept"] == pytest.approx(1.0, abs=0.3)
    assert fitted.estimator.predict(x.reshape(-1, 1)).shape == x.shape


def test_an_upper_quantile_lies_above_the_median() -> None:
    rng = np.random.default_rng(3)
    x = rng.uniform(0, 10, 400)
    y = x + rng.normal(0, 1, 400)
    low = fit_regression(KIND_QUANTILE, x, y, RegressionSettings(quantile=0.5)).details["intercept"]
    high = fit_regression(KIND_QUANTILE, x, y, RegressionSettings(quantile=0.9)).details["intercept"]
    assert high - low == pytest.approx(1.28, abs=0.35)

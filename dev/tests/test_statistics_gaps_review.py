"""Edge cases of the analyses added for the scikit-learn and statsmodels gaps, found on review."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import discriminant as da
from app.analysis import linear_model as lm
from app.analysis import statistics as st
from app.analysis import time_series as ts
from app.analysis.meta import mediation
from app.analysis.regression import RegressionSettings, fit_regression
from app.analysis.repeated import greenhouse_geisser


@pytest.mark.parametrize("kind", ["rlm", "quantile"])
@pytest.mark.parametrize(("x_scale", "y_scale"), [(86400.0, 1.0), (1e-9, 1e-12)])
def test_a_robust_line_does_not_depend_on_the_units(kind, x_scale, y_scale) -> None:
    rng = np.random.default_rng(1)
    x = np.arange(30.0)
    y = 3.0 * x + rng.normal(0, 1, 30)
    plain = fit_regression(kind, x, y, RegressionSettings()).details
    offset = 1.7e9 if x_scale > 1 else 0.0
    scaled = fit_regression(kind, offset + x * x_scale, y * y_scale, RegressionSettings()).details
    assert scaled["slope"] * x_scale / y_scale == pytest.approx(plain["slope"], rel=1e-4)


def test_kappa_reads_the_levels_whatever_their_order() -> None:
    first = ["low", "high", "mid", "low", "high", "mid", "low", "mid"]
    second = ["mid", "high", "mid", "low", "high", "low", "low", "mid"]
    rows = st.agreement_measures(st.contingency_table(first, second))
    from sklearn.metrics import cohen_kappa_score

    assert [r["estimate"] for r in rows] == pytest.approx([
        cohen_kappa_score(first, second, labels=["high", "low", "mid"], weights=w) for w in (None, "linear", "quadratic")])
    assert "high < low < mid" in rows[1]["note"]


def test_kappa_when_one_rater_leaves_a_level_unused() -> None:
    from sklearn.metrics import cohen_kappa_score

    first, second = [1, 2, 3, 1, 2, 3, 1], [1, 2, 2, 1, 2, 1, 1]
    rows = st.agreement_measures(st.contingency_table(first, second))
    assert rows[0]["estimate"] == pytest.approx(cohen_kappa_score(first, second))


def _counts() -> pd.DataFrame:
    rng = np.random.default_rng(1)
    a = rng.normal(0, 1, 400)
    poisson = rng.poisson(np.exp(1 + 0.5 * a))
    return pd.DataFrame({"a": a, "poisson": poisson, "even": rng.binomial(8, 0.5, 400), "noise": rng.normal(0, 1, 400),
                         "g": rng.integers(0, 20, 400).astype(str),
                         "both": np.where(rng.random(400) < 0.3, 0, rng.negative_binomial(2, 2 / (2 + np.exp(1.5 + 0.5 * a))))})


def _fit(frame, response, **spec) -> lm.ResponseFit:
    return lm.fit_models(frame, lm.ModelSpec([lm.Factor("a")], [response], [("a",)], **spec))[0]


def test_counts_that_do_not_need_the_extra_parameter_say_so() -> None:
    with pytest.raises(ValueError, match="Use Poisson"):
        _fit(_counts(), "even", personality="glm", family="negbin")


def test_the_zero_inflated_negative_binomial_fits_data_of_its_own() -> None:
    fit = _fit(_counts(), "both", personality="glm", family="zinb")
    assert fit.estimates["Std Error"].notna().all()
    assert 0.1 < fit.summary["Share of extra zeros"] < 0.5 and fit.summary["Dispersion (alpha)"] > 0.1


@pytest.mark.parametrize("personality", ["glm", "gee"])
@pytest.mark.parametrize(("family", "response"), [("binomial", "poisson"), ("poisson", "noise"), ("gamma", "noise")])
def test_a_response_the_distribution_cannot_give_is_refused(personality, family, response) -> None:
    with pytest.raises(ValueError, match=response):
        _fit(_counts(), response, personality=personality, family=family, group="g")


def test_the_roc_of_memorised_noise_is_that_of_chance() -> None:
    rng = np.random.default_rng(2)
    frame = pd.DataFrame(rng.normal(size=(200, 2)), columns=["u", "v"])
    frame["g"] = np.repeat(["a", "b"], 100)
    found = da.discriminant(frame, "g", ["u", "v"], method=da.KNN, weights="distance")
    assert found.summary["Misclassified"] == 0  # each row is its own nearest neighbour
    assert next(iter(found.auc.values())) == pytest.approx(0.5, abs=0.12)


@pytest.mark.parametrize("method", [key for key, _label in da.METHODS])
def test_every_method_is_cross_validated_and_small_groups_too(method) -> None:
    rng = np.random.default_rng(3)
    frame = pd.DataFrame(rng.normal(size=(26, 2)), columns=["u", "v"])
    frame["g"] = ["a"] * 6 + ["b"] * 20
    frame.loc[frame["g"] == "a", "u"] += 6.0
    assert da.discriminant(frame, "g", ["u", "v"], method=method).summary["Cross-validated accuracy"] > 0.85


def test_more_covariates_than_rows_give_no_f_test() -> None:
    rng = np.random.default_rng(4)
    names = [f"v{i}" for i in range(30)]
    frame = pd.DataFrame(rng.normal(size=(24, 30)), columns=names).assign(g=["a"] * 12 + ["b"] * 12)
    summary = da.discriminant(frame, "g", names, method=da.BAYES).summary
    assert np.isnan(summary["Approx. F"]) and np.isnan(summary["Wilks' lambda"])


def test_greenhouse_geisser_is_box_s_formula() -> None:
    rng = np.random.default_rng(5)
    cells = rng.normal(size=(12, 4)) * [1, 1, 3, 6] + rng.normal(size=(12, 1))
    s, k = np.cov(cells, rowvar=False), 4
    top = (k * (np.trace(s) / k - s.mean())) ** 2
    bottom = (k - 1) * ((s ** 2).sum() - 2 * k * (s.mean(axis=1) ** 2).sum() + k ** 2 * s.mean() ** 2)
    assert greenhouse_geisser(cells, [4], [True]) == pytest.approx(top / bottom)
    assert greenhouse_geisser(cells, [2, 2], [True, False]) == pytest.approx(1.0)  # two levels are always spherical


def test_repeated_measures_reports_the_correction() -> None:
    rng = np.random.default_rng(6)
    frame = pd.DataFrame([(s, c, s + k * 0.8 + rng.normal() * (1 + 3 * k)) for s in range(12) for k, c in enumerate("ABC")],
                         columns=["s", "c", "y"])
    fit = lm.fit_models(frame, lm.ModelSpec([lm.Factor("c", kind=lm.NOMINAL)], ["y"], [("c",)],
                                            personality="repeated", group="s"))[0]
    row = fit.anova.iloc[0]
    assert 0.5 <= row["G-G epsilon"] < 1.0 and np.isfinite(row["Prob > F (G-G)"])


def test_manova_refuses_a_response_that_repeats_another() -> None:
    rng = np.random.default_rng(7)
    frame = pd.DataFrame({"a": rng.normal(size=30), "u": rng.normal(size=30)})
    frame["w"] = 2 * frame["u"] + 1
    with pytest.raises(ValueError, match="combination of the others"):
        lm.fit_models(frame, lm.ModelSpec([lm.Factor("a")], ["u", "w"], [("a",)], personality="manova"))


def test_mediation_is_two_least_squares_lines() -> None:
    rng = np.random.default_rng(8)
    x = rng.normal(50, 10, 200)
    m = 0.5 * x + rng.normal(0, 3, 200)
    y = 2 * m + 0.3 * x + rng.normal(0, 5, 200)
    found = mediation(x, m, y, resamples=200).set_index("Effect")["Estimate"]
    direct, b = np.linalg.lstsq(np.column_stack([np.ones(200), x, m]), y, rcond=None)[0][1:]
    assert found["Direct"] == pytest.approx(direct) and found["b (mediator to y)"] == pytest.approx(b)
    assert found["Total"] == pytest.approx(np.polyfit(x, y, 1)[0])
    with pytest.raises(ValueError, match="same line"):
        mediation(x, 2 * x + 1, y)


def test_theta_is_validated_and_a_useless_second_season_is_said() -> None:
    rng = np.random.default_rng(9)
    frame = pd.DataFrame({"y": np.cumsum(rng.normal(size=80)) + 50})
    found = ts.analyse(frame, "y", model=ts.THETA, season=0, second_season=20, validate=True)
    assert len(found.validation) >= 2 and np.isfinite(found.validation.loc[0, "RMSE"])
    assert any("second season" in note for note in found.notes)
    # exactly two of the longer season: MSTL would drop it
    found = ts.analyse(frame, "y", model=ts.NONE, season=4, second_season=40)
    assert "Seasonal" in found.rows and "Seasonal 40" not in found.rows

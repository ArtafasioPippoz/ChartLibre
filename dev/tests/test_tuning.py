"""Choosing C, gamma and the number of neighbours by cross-validation, in Regression and Discriminant."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.analysis import discriminant as da
from app.analysis.regression import RegressionSettings, fit_regression


def _wave(n: int = 200) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(0)
    x = np.sort(rng.uniform(0, 20, n))
    return x, np.sin(x) + rng.normal(0, 0.3, n)


@pytest.mark.parametrize("kind", ["svr", "knn"])
def test_the_choice_follows_a_wave_better_than_the_defaults(kind) -> None:
    errors = []
    for tune in (False, True):
        found = fit_regression(kind, *_wave(), RegressionSettings(tune=tune))
        errors.append(np.sqrt(np.mean((found.y - np.sin(found.x)) ** 2)))
    assert errors[1] < errors[0]
    assert any(key.startswith("chosen") for key in found.details)


def test_the_choice_does_not_depend_on_the_units() -> None:
    x, y = _wave(100)
    plain = fit_regression("svr", x, y, RegressionSettings(tune=True)).details
    scaled = fit_regression("svr", 1.7e9 + 86400 * x, 1e-6 * y, RegressionSettings(tune=True)).details
    assert (plain["chosen C"], plain["chosen gamma"]) == (scaled["chosen C"], scaled["chosen gamma"])


def test_too_few_points_are_refused() -> None:
    with pytest.raises(ValueError, match="too few"):
        fit_regression("knn", np.arange(3.0), np.arange(3.0), RegressionSettings(tune=True))


def _groups(method: str, **settings) -> da.DiscriminantResult:
    rng = np.random.default_rng(1)
    frame = pd.DataFrame(rng.normal(size=(150, 2)), columns=["u", "v"])
    frame["g"] = settings.pop("labels", None) or list(np.where(np.hypot(frame["u"], frame["v"]) < 1.1, "in", "out"))
    return da.discriminant(frame, "g", ["u", "v"], method=method, **settings)


@pytest.mark.parametrize(("method", "names"), [
    (da.SVM, {"Penalty C (chosen)", "Gamma (chosen)"}), (da.KNN, {"Neighbours (chosen)"})])
def test_discriminant_says_what_it_chose(method, names) -> None:
    found = _groups(method, tune=True)
    assert names <= set(found.summary) and found.summary["Cross-validated accuracy"] > 0.85
    assert not names & set(_groups(method).summary)


def test_the_accuracy_is_not_flattered_by_the_choice() -> None:
    labels = list(np.random.default_rng(5).permutation(["a", "b"] * 75))
    assert _groups(da.KNN, tune=True, labels=labels).summary["Cross-validated accuracy"] == pytest.approx(0.5, abs=0.12)


def test_gamma_changes_the_machine_and_tune_is_ignored_elsewhere() -> None:
    assert _groups(da.SVM, gamma=50.0).summary["Misclassified"] < _groups(da.SVM, gamma=0.01).summary["Misclassified"]
    assert _groups(da.LINEAR, tune=True).summary == pytest.approx(_groups(da.LINEAR).summary)


def test_regression_hides_what_is_chosen() -> None:
    from app.data_operations import regression_dialog as rd

    params = {param.name: param for param in rd.SeriesRegressionDialog.PARAMS}
    values = {"model": rd.REGRESSION_SVR, "tune": True}
    assert params["tune"].is_visible(values) and params["tube"].is_visible(values)
    assert not params["c"].is_visible(values) and not params["gamma"].is_visible(values)
    assert params["c"].is_visible({**values, "tune": False})

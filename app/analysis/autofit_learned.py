"""Autofit's models without a formula: the scikit-learn ones of Regression, scored by cross-validation.

A forest has no number of parameters to charge. Its error on points left out of the fit takes that place: n times
the log of it is what AIC estimates (Stone, 1977), so these models stand in the same ranking as the formulas.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Any

import numpy as np

from app.analysis import Stopped

#: Regression's name of each model, its engine's, and the settings it is tried with (RegressionSettings).
MODELS: dict[str, tuple[str, dict[str, Any]]] = {
    "Isotonic (monotone)": ("isotonic", {}),
    "Random Forest": ("random_forest", {"min_leaf": 5}),
    "Gradient Boosting": ("gradient_boosting", {"min_leaf": 5}),
    "Support Vector (SVR)": ("svr", {"tune": True}),
    "Nearest Neighbors (k-NN)": ("knn", {"tune": True}),
}
FOLDS = 10
#: Fewer points say nothing once a part of them is left out.
FEWEST_POINTS = 20
#: Points a model learns from, at most: a support vector machine's time grows with their square.
TRAINED_ROWS = 3_000


def predict(name: str, estimator: Any, x: np.ndarray) -> np.ndarray:
    features = x if MODELS[name][0] == "isotonic" else x.reshape(-1, 1)
    return np.asarray(estimator.predict(features), dtype=float)


def fit(name: str, x: np.ndarray, y: np.ndarray, *, seed: int,
        should_stop: Callable[[], bool] | None = None) -> tuple[Any, np.ndarray, np.ndarray]:
    """The estimator fitted to (x, y), its values there, and those each point has when it is left out of the fit."""
    from app.analysis.regression import RegressionSettings, fit_regression

    kind, settings = MODELS[name]
    random = np.random.default_rng(seed)

    def fitted(rows: np.ndarray, chosen: dict[str, Any]) -> Any:
        if should_stop is not None and should_stop():
            raise Stopped("Autofit was stopped.")
        if rows.size > TRAINED_ROWS:
            rows = np.sort(random.choice(rows, TRAINED_ROWS, replace=False))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return fit_regression(kind, x[rows], y[rows], RegressionSettings(**chosen))

    whole = fitted(np.arange(x.size), settings)
    # What was chosen by cross-validation on all the points is kept in every fold, not chosen ten times more.
    chosen = dict(settings)
    if kind == "svr":
        chosen = {"c": whole.details["chosen C"], "gamma": whole.details["chosen gamma"]}
    elif kind == "knn":
        chosen = {"neighbors": whole.details["chosen neighbors"]}
    left_out = np.empty(x.size)
    for fold in np.array_split(random.permutation(x.size), FOLDS):
        rest = np.setdiff1d(np.arange(x.size), fold)
        left_out[fold] = predict(name, fitted(rest, chosen).estimator, x[fold])
    return whole.estimator, predict(name, whole.estimator, x), left_out

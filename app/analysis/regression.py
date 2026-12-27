"""Regression: the arithmetic behind the Regression data operation.

Robust (RANSAC, Huber, Theil-Sen) and non-parametric (isotonic, random
forest, gradient boosting, support vector, nearest neighbours) regression of one series, predicted over a dense evenly
spaced grid across its own x range - so a forest does not read as a jagged
line through exactly the input points. Plain arrays in, no Qt, nothing
logged.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import TransformedTargetRegressor
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import HuberRegressor, RANSACRegressor, TheilSenRegressor
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR

from app.analysis import NUMERICAL_FAILURES
from app.analysis.models import CONTINUOUS, PICKLED, Feature, SavedModel
from app.analysis.tuning import choose_neighbors, choose_svm
from app.utils.config import get_constant

KIND_RANSAC = "ransac"
KIND_HUBER = "huber"
KIND_ISOTONIC = "isotonic"
KIND_RANDOM_FOREST = "random_forest"
KIND_GRADIENT_BOOSTING = "gradient_boosting"
KIND_THEIL_SEN = "theil_sen"
KIND_SVR = "svr"
KIND_KNN = "knn"
KIND_RLM = "rlm"
KIND_QUANTILE = "quantile"

#: Points in the dense evaluation grid every model predicts over.
GRID_POINTS = get_constant("regression_curve_points", 200)


@dataclass(frozen=True, slots=True)
class RegressionSettings:
    """What a model reads besides the data; each kind reads its own."""

    #: RANSAC: random subsets tried before the best is kept.
    max_trials: int = 100
    #: RANSAC: how far from the line a point still counts as one of it, in y's units; 0 is the library's
    #: own, the median absolute deviation of y - which on a steep line lets the outliers in.
    inlier_threshold: float = 0.0
    #: Huber: robustness/efficiency trade-off, and the ridge penalty.
    epsilon: float = 1.35
    alpha: float = 0.0001
    #: Isotonic: "auto", "true" (increasing) or "false" (decreasing).
    increasing: str = "auto"
    #: Forest and boosting: trees, depth (0 = the library's default) and, for
    #: boosting, the learning rate.
    n_estimators: int = 100
    max_depth: int = 0
    learning_rate: float = 0.1
    #: Forest and boosting: the fewest points a leaf may hold. More is a smoother curve.
    min_leaf: int = 1
    #: Support vector: penalty, half-width of the tube and RBF width (0 = the library's "scale"), all in
    #: standard deviations of x and y.
    c: float = 1.0
    tube: float = 0.1
    gamma: float = 0.0
    #: Nearest neighbours: how many, and "uniform" or "distance" weights.
    neighbors: int = 5
    weights: str = "uniform"
    #: Support vector and nearest neighbours: choose C and gamma, or how many neighbours, by cross-validation.
    tune: bool = False
    #: M-estimator: "bisquare" (Tukey) or "huber" weights.
    norm: str = "bisquare"
    #: Quantile regression: the quantile of y the line follows, 0.5 the median.
    quantile: float = 0.5


class LineEstimator:
    """A fitted straight line, with scikit-learn's predict and score."""

    def __init__(self, intercept: float, slope: float) -> None:
        self.intercept_, self.coef_ = float(intercept), np.array([float(slope)])

    def predict(self, features: np.ndarray) -> np.ndarray:
        return self.intercept_ + np.asarray(features, dtype=float).reshape(-1) * self.coef_[0]

    def score(self, features: np.ndarray, y: np.ndarray) -> float:
        spread = float(((y - np.mean(y)) ** 2).sum())
        return 1.0 - float(((y - self.predict(features)) ** 2).sum()) / spread if spread else float("nan")


@dataclass(frozen=True, slots=True)
class Regression:
    """The fitted curve over the grid, and what the fit can say about itself."""

    x: np.ndarray
    y: np.ndarray
    #: "inliers" (RANSAC), "outliers" (Huber), "r2" where the model scores.
    details: dict[str, Any] = field(default_factory=dict)
    #: The fitted scikit-learn estimator, for a model kept for later (RegressionModel).
    estimator: Any = None


def fit_regression(
    kind: str,
    x: np.ndarray,
    y: np.ndarray,
    settings: RegressionSettings | None = None,
) -> Regression:
    """Fit *kind* to ``(x, y)`` and predict it over :data:`GRID_POINTS` points."""
    settings = settings or RegressionSettings()
    x_grid = np.linspace(float(x.min()), float(x.max()), GRID_POINTS)
    details: dict[str, Any] = {}

    if kind == KIND_ISOTONIC:
        increasing: bool | str = (
            settings.increasing if settings.increasing == "auto" else settings.increasing == "true"
        )
        estimator = IsotonicRegression(increasing=increasing, out_of_bounds="clip")
        estimator.fit(x, y)
        return Regression(x_grid, np.asarray(estimator.predict(x_grid), dtype=float), details, estimator)

    features = x.reshape(-1, 1)
    features_grid = x_grid.reshape(-1, 1)

    if kind == KIND_RANSAC:
        estimator = RANSACRegressor(max_trials=int(settings.max_trials), random_state=0,
                                    residual_threshold=float(settings.inlier_threshold) or None)
        estimator.fit(features, y)
        inlier_mask = getattr(estimator, "inlier_mask_", None)
        if inlier_mask is not None:
            details["inliers"] = f"{int(np.count_nonzero(inlier_mask))}/{inlier_mask.size}"

    elif kind == KIND_HUBER:
        estimator = HuberRegressor(epsilon=float(settings.epsilon), alpha=float(settings.alpha))
        estimator.fit(features, y)
        outliers = getattr(estimator, "outliers_", None)
        if outliers is not None:
            details["outliers"] = int(np.count_nonzero(outliers))

    elif kind == KIND_RANDOM_FOREST:
        estimator = RandomForestRegressor(
            n_estimators=int(settings.n_estimators),
            max_depth=int(settings.max_depth) or None,
            min_samples_leaf=max(1, int(settings.min_leaf)),
            random_state=0,
        )
        estimator.fit(features, y)

    elif kind == KIND_GRADIENT_BOOSTING:
        estimator = GradientBoostingRegressor(
            n_estimators=int(settings.n_estimators),
            learning_rate=float(settings.learning_rate),
            max_depth=int(settings.max_depth) or 3,
            min_samples_leaf=max(1, int(settings.min_leaf)),
            random_state=0,
        )
        estimator.fit(features, y)

    elif kind == KIND_THEIL_SEN:
        estimator = TheilSenRegressor(random_state=0)
        estimator.fit(features, y)

    elif kind == KIND_SVR:
        # Both standardised, so C, epsilon and gamma mean the same whatever the units.
        c, gamma = float(settings.c), float(settings.gamma)
        if settings.tune:
            chosen = choose_svm(features, y, classes=False, tube=float(settings.tube))
            c, gamma = chosen["c"], chosen["gamma"]
            details["chosen C"], details["chosen gamma"] = c, gamma
        estimator = TransformedTargetRegressor(
            regressor=make_pipeline(
                StandardScaler(),
                SVR(C=c, epsilon=float(settings.tube), gamma=gamma or "scale"),
            ),
            transformer=StandardScaler(),
        )
        estimator.fit(features, y)
        details["support vectors"] = f"{estimator.regressor_[-1].support_.size}/{y.size}"

    elif kind == KIND_KNN:
        neighbors = max(1, min(int(settings.neighbors), y.size))
        if settings.tune:
            neighbors = choose_neighbors(features, y, classes=False, weights=settings.weights)
        estimator = KNeighborsRegressor(n_neighbors=neighbors, weights=settings.weights)
        estimator.fit(features, y)
        details["chosen neighbors" if settings.tune else "neighbors"] = neighbors

    elif kind in (KIND_RLM, KIND_QUANTILE):
        import statsmodels.api as sm

        if y.size < 3 or np.ptp(x) == 0:
            raise ValueError("A line needs at least three points at two different x.")
        # On standardised values: with dates or very small numbers the quantile fit's own tolerances stop it early.
        x_mid, x_unit = float(np.mean(x)), float(np.std(x))
        y_mid, y_unit = float(np.mean(y)), float(np.std(y)) or 1.0
        design = sm.add_constant((np.asarray(x, dtype=float) - x_mid) / x_unit, has_constant="add")
        target = (y - y_mid) / y_unit
        if kind == KIND_RLM:
            norm = sm.robust.norms.HuberT() if settings.norm == "huber" else sm.robust.norms.TukeyBiweight()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # a scale of zero: most points lie exactly on the line
                result = sm.RLM(target, design, M=norm).fit()
            details["downweighted"] = int(np.count_nonzero(result.weights < 0.5))
        else:
            result = sm.QuantReg(target, design).fit(q=float(settings.quantile))
            details["quantile"] = float(settings.quantile)
        slope = float(result.params[1]) * y_unit / x_unit
        estimator = LineEstimator(y_mid + float(result.params[0]) * y_unit - slope * x_mid, slope)
        details["slope"] = slope
        details["intercept"] = estimator.intercept_

    else:
        raise ValueError(f"Unsupported regression: {kind}")

    y_grid = estimator.predict(features_grid)
    try:
        details["r2"] = float(estimator.score(features, y))
    except NUMERICAL_FAILURES:  # a degenerate sample cannot be scored
        pass
    return Regression(x_grid, np.asarray(y_grid, dtype=float), details, estimator)


# ----------------------------------------------------------------------
# The model kept for later (ID01)
# ----------------------------------------------------------------------
@SavedModel.register
class RegressionModel(SavedModel):
    """A series' regression that scores new rows: y from one x column, by the estimator that drew the curve.

    A pickled kind (a scikit-learn estimator): kept in the project and run on a computer that trusts it. Outside
    the x range it was fitted on, an isotonic model holds its end value and a forest its last leaf; the linear
    ones (RANSAC, Huber, Theil-Sen) extend
    their line, a support vector one returns towards a level value and nearest neighbours hold the end ones.
    """

    KIND = "series_regression"
    FORM = PICKLED

    def __init__(self, response: str, predictor: str, estimator: Any, kind: str, *,
                 summary: dict[str, Any] | None = None, source_table: str = "") -> None:
        super().__init__(response, [Feature(predictor, CONTINUOUS)], summary=summary, source_table=source_table)
        self.estimator = estimator
        self.kind = kind

    def predict_matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        if frame.empty:
            return pd.DataFrame(columns=["Prediction"])
        x = pd.to_numeric(frame[self.features[0].name], errors="coerce").to_numpy(dtype=float)
        values = self.estimator.predict(x if self.kind == KIND_ISOTONIC else x.reshape(-1, 1))
        return pd.DataFrame({"Prediction": np.asarray(values, dtype=float)}, index=frame.index)

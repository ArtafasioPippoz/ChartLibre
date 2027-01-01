"""Robust and machine-learning regression of a chart series.

A separate dialog from Fit rather than another model on its combo: Fit's
whole shape is "an algebraic expression with named parameters" - Gaussian,
polynomial, a user function - fitted through ``scipy.optimize.curve_fit``
and reported as those parameters. None of the models here have that
shape. RANSAC, Huber and Theil-Sen are still linear regressions, but robust to
outliers rather than interpretable beyond a slope and an intercept;
Isotonic, Random Forest, Gradient Boosting, support vector and nearest
neighbours are non-parametric - there is
no "amplitude, center, width" to report, only a fitted curve. Bolting them
onto Fit's model tree would mean pretending they belong to a family they
do not.

Every model here reads one series' (x, y), fits against it, and predicts
over a dense evenly-spaced grid across the series' own x range - not only
at the original x's, which is what keeps a Random Forest or Gradient
Boosting fit from reading as a jagged line through exactly the input
points.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np

from app import SVG
from app.analysis.regression import (
    KIND_GRADIENT_BOOSTING,
    KIND_HUBER,
    KIND_ISOTONIC,
    KIND_KNN,
    KIND_QUANTILE,
    KIND_RLM,
    KIND_RANDOM_FOREST,
    KIND_RANSAC,
    KIND_SVR,
    KIND_THEIL_SEN,
    RegressionModel,
    RegressionSettings,
    fit_regression,
)
from app.data.data_source import row_value
from app.plugin_api import reading_guide
from app.plugin_api.data_operations.dialog_base import (
    DataOperationDialogBase,
    OperationModel,
)
from app.plugin_api.data_operations.parameter_spec import (
    BoolParam,
    ChoiceParam,
    FloatParam,
    IntParam,
)
from app.plugin_api.data_operations.results import XYResult
from app.utils import report_html

# --- Models -------------------------------------------------------------

REGRESSION_RANSAC = "RANSAC (robust linear)"
REGRESSION_HUBER = "Huber (robust linear)"
REGRESSION_ISOTONIC = "Isotonic (monotone)"
REGRESSION_RANDOM_FOREST = "Random Forest"
REGRESSION_GRADIENT_BOOSTING = "Gradient Boosting"
REGRESSION_THEIL_SEN = "Theil-Sen (robust linear)"
REGRESSION_SVR = "Support Vector (SVR)"
REGRESSION_KNN = "Nearest Neighbors (k-NN)"
REGRESSION_RLM = "M-estimator (robust linear)"
REGRESSION_QUANTILE = "Quantile (median and others)"

#: The models offered, in combo order, with their documentation.
REGRESSION_MODELS: dict[str, OperationModel] = {
    REGRESSION_RANSAC: OperationModel(
        doc_title="scikit-learn RANSACRegressor",
        doc_url="https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.RANSACRegressor.html",
    ),
    REGRESSION_HUBER: OperationModel(
        doc_title="scikit-learn HuberRegressor",
        doc_url="https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.HuberRegressor.html",
    ),
    REGRESSION_ISOTONIC: OperationModel(
        doc_title="Isotonic regression",
        doc_url="https://en.wikipedia.org/wiki/Isotonic_regression",
    ),
    REGRESSION_RANDOM_FOREST: OperationModel(
        doc_title="Random forest",
        doc_url="https://en.wikipedia.org/wiki/Random_forest",
    ),
    REGRESSION_GRADIENT_BOOSTING: OperationModel(
        doc_title="Gradient boosting",
        doc_url="https://en.wikipedia.org/wiki/Gradient_boosting",
    ),
    REGRESSION_THEIL_SEN: OperationModel(
        doc_title="Theil-Sen estimator",
        doc_url="https://en.wikipedia.org/wiki/Theil%E2%80%93Sen_estimator",
    ),
    REGRESSION_SVR: OperationModel(
        doc_title="scikit-learn SVR",
        doc_url="https://scikit-learn.org/stable/modules/generated/sklearn.svm.SVR.html",
    ),
    REGRESSION_KNN: OperationModel(
        doc_title="k-nearest neighbors",
        doc_url="https://en.wikipedia.org/wiki/K-nearest_neighbors_algorithm",
    ),
    REGRESSION_RLM: OperationModel(
        doc_title="Robust regression",
        doc_url="https://en.wikipedia.org/wiki/Robust_regression",
    ),
    REGRESSION_QUANTILE: OperationModel(
        doc_title="Quantile regression",
        doc_url="https://en.wikipedia.org/wiki/Quantile_regression",
    ),
}

#: The engine's name for each model.
_KIND: dict[str, str] = {
    REGRESSION_RANSAC: KIND_RANSAC,
    REGRESSION_HUBER: KIND_HUBER,
    REGRESSION_ISOTONIC: KIND_ISOTONIC,
    REGRESSION_RANDOM_FOREST: KIND_RANDOM_FOREST,
    REGRESSION_GRADIENT_BOOSTING: KIND_GRADIENT_BOOSTING,
    REGRESSION_THEIL_SEN: KIND_THEIL_SEN,
    REGRESSION_SVR: KIND_SVR,
    REGRESSION_KNN: KIND_KNN,
    REGRESSION_RLM: KIND_RLM,
    REGRESSION_QUANTILE: KIND_QUANTILE,
}

# Re-exported for callers/tests, matching calculus_dialog.py's own convention.
DEST_SAME_AXIS = DataOperationDialogBase.DEST_SAME_AXIS
DEST_NEW_AXIS = DataOperationDialogBase.DEST_NEW_AXIS
DEST_NEW_FIGURE = DataOperationDialogBase.DEST_NEW_FIGURE


def source_names(sql: str, series: str) -> tuple[str, str, str]:
    """(x column, y column, table) a series' query reads - what a model kept from it will ask a table for.

    ``SELECT "month" AS "x", "co2" AS "y" FROM "t"`` gives ("month", "co2", "t"). An x or y that is not a plain
    column (an expression, a function) keeps the role's own name, "x" or "y" - the series' name for y.
    """
    def column(role: str, default: str) -> str:
        found = re.search(rf'(?:\bSELECT|,)\s*(?:"([^"]+)"|(\w+))\s+AS\s+"?{role}"?(?=\s*(?:,|FROM\b))', sql, re.IGNORECASE)
        return (found.group(1) or found.group(2)) if found else default

    table = re.search(r'\bFROM\s+(?:"([^"]+)"|(\w+))', sql, re.IGNORECASE)
    return column("x", "x"), column("y", series or "y"), (table.group(1) or table.group(2)) if table else ""


@dataclass(slots=True)
class RegressionResult(XYResult):
    """One fitted curve for one source series."""

    source_name: str
    result_name: str
    model: str
    x: np.ndarray
    y: np.ndarray
    metadata: dict[str, Any] = field(default_factory=dict)
    #: The model that scores new rows (Save as model...); "model" above is the method's name.
    fitted: Any = None


class SeriesRegressionDialog(DataOperationDialogBase):
    """Fit a robust or non-parametric regression model to a chart series."""

    TRY_A_CHANGE = True

    #: Where the result goes: the Charts tab's "Draw on".
    DESTINATIONS = (DataOperationDialogBase.DEST_SAME_AXIS, DataOperationDialogBase.DEST_NEW_AXIS, DataOperationDialogBase.DEST_NEW_FIGURE)
    DEFAULT_DESTINATION = DataOperationDialogBase.DEST_SAME_AXIS

    MODELS = REGRESSION_MODELS
    MODEL_TOOLTIP = 'Choose the regression model.'

    Name: str = "Regression"
    Description = "Robust and ML regression models"

    #: Computed on a worker thread: see DataOperationDialogBase.evaluate.
    RUN_IN_BACKGROUND = True

    PARAMS = (
        FloatParam(
            "inlier_threshold",
            "Inlier threshold",
            tooltip=(
                "How far from the line, in the units of y, a point still counts as "
                "part of it; farther ones are outliers and are ignored. Auto is the "
                "median absolute deviation of y: too wide on a steep line."
            ),
            default_value=0.0,
            minimum=0.0,
            maximum=1e12,
            decimals=6,
            step=0.1,
            special_text="Auto",
            visible_for={"model": (REGRESSION_RANSAC,)},
        ),
        IntParam(
            "max_trials",
            "Max trials",
            tooltip="How many random subsets RANSAC tries before keeping the best one.",
            default_value=100,
            minimum=10,
            maximum=10_000,
            visible_for={"model": (REGRESSION_RANSAC,)},
        ),
        FloatParam(
            "epsilon",
            "Epsilon",
            tooltip=(
                "Robustness/efficiency trade-off: values closer to 1 down-weight "
                "more points as outliers, larger values behave more like an "
                "ordinary least-squares fit."
            ),
            default_value=1.35,
            minimum=1.0,
            maximum=10.0,
            visible_for={"model": (REGRESSION_HUBER,)},
        ),
        FloatParam(
            "alpha",
            "Regularization",
            tooltip="L2 regularization strength.",
            default_value=0.0001,
            minimum=0.0,
            maximum=10.0,
            decimals=6,
            step=0.0001,
            visible_for={"model": (REGRESSION_HUBER,)},
        ),
        ChoiceParam(
            "increasing",
            "Direction",
            tooltip="Whether the fitted curve must rise, fall, or whichever the data itself suggests.",
            choices=(
                ("Auto", "auto"),
                ("Increasing", "true"),
                ("Decreasing", "false"),
            ),
            default_value="auto",
            visible_for={"model": (REGRESSION_ISOTONIC,)},
        ),
        IntParam(
            "n_estimators",
            "Trees",
            tooltip="Number of trees in the ensemble. More is smoother and slower.",
            default_value=100,
            minimum=10,
            maximum=2000,
            visible_for={"model": (REGRESSION_RANDOM_FOREST, REGRESSION_GRADIENT_BOOSTING)},
        ),
        IntParam(
            "max_depth",
            "Max depth",
            tooltip="Deepest a single tree may grow. 0 means unlimited.",
            default_value=0,
            minimum=0,
            maximum=100,
            visible_for={"model": (REGRESSION_RANDOM_FOREST, REGRESSION_GRADIENT_BOOSTING)},
        ),
        IntParam(
            "min_leaf",
            "Points per leaf",
            tooltip="The fewest points a tree may average together. More gives a smoother curve that follows the noise less.",
            default_value=1,
            minimum=1,
            maximum=10_000,
            visible_for={"model": (REGRESSION_RANDOM_FOREST, REGRESSION_GRADIENT_BOOSTING)},
        ),
        FloatParam(
            "learning_rate",
            "Learning rate",
            tooltip="How much each boosting stage corrects the previous one.",
            default_value=0.1,
            minimum=0.001,
            maximum=1.0,
            decimals=3,
            step=0.01,
            visible_for={"model": (REGRESSION_GRADIENT_BOOSTING,)},
        ),
        BoolParam(
            "tune",
            "Choose by cross-validation",
            tooltip="Tries several values of C and gamma, or of the number of neighbors, and keeps those that best "
                    "predict points left out of the fit.",
            default_value=False,
            visible_for={"model": (REGRESSION_SVR, REGRESSION_KNN)},
        ),
        FloatParam(
            "c",
            "Penalty C",
            tooltip="How much a point outside the tube costs. More follows the data more closely.",
            default_value=1.0,
            minimum=0.001,
            maximum=1e6,
            decimals=3,
            visible_for={"model": (REGRESSION_SVR,), "tune": (False,)},
        ),
        FloatParam(
            "tube",
            "Epsilon",
            tooltip="Half-width of the tube around the curve where errors cost nothing, in standard deviations of y.",
            default_value=0.1,
            minimum=0.0,
            maximum=10.0,
            decimals=3,
            step=0.05,
            visible_for={"model": (REGRESSION_SVR,)},
        ),
        FloatParam(
            "gamma",
            "Gamma",
            tooltip="How local the radial basis kernel is. More gives a wigglier curve.",
            default_value=0.0,
            minimum=0.0,
            maximum=1e6,
            decimals=3,
            step=0.1,
            special_text="Auto",
            visible_for={"model": (REGRESSION_SVR,), "tune": (False,)},
        ),
        IntParam(
            "neighbors",
            "Neighbors",
            tooltip="How many of the closest points are averaged. More gives a smoother curve.",
            default_value=5,
            minimum=1,
            maximum=10_000,
            visible_for={"model": (REGRESSION_KNN,), "tune": (False,)},
        ),
        ChoiceParam(
            "weights",
            "Weights",
            tooltip=("Uniform counts every neighbor alike; by distance, the closer ones count more - and the curve "
                     "then passes through the points, so R² says nothing."),
            choices=(
                ("Uniform", "uniform"),
                ("By distance", "distance"),
            ),
            default_value="uniform",
            visible_for={"model": (REGRESSION_KNN,)},
        ),
        ChoiceParam(
            "norm",
            "Weight function",
            tooltip="Bisquare gives a far point no weight at all; Huber only less.",
            choices=(("Bisquare (Tukey)", "bisquare"), ("Huber", "huber")),
            default_value="bisquare",
            visible_for={"model": (REGRESSION_RLM,)},
        ),
        FloatParam(
            "quantile",
            "Quantile",
            tooltip="The share of the points that lies under the line: 0.5 is the median line, 0.9 the upper edge.",
            default_value=0.5,
            minimum=0.01,
            maximum=0.99,
            decimals=2,
            step=0.05,
            visible_for={"model": (REGRESSION_QUANTILE,)},
        ),
    )

    Icon = SVG.REGRESSION
    Keywords: str = (
        "regressione robust robusta machine learning random forest gradient boosting svr huber ransac "
        "theil-sen rlm bisquare tukey quantile quantile regression mediana support vector knn k-nn nearest neighbors vicini ml"
    )
    Goals: ClassVar[list[str]] = ["relate", "predict"]
    Category: str = "Models"
    Order: int = 33

    WINDOW_SIZE = (760, 640)
    SELECTS_ALL_SERIES = True

    # ------------------------------------------------------------------
    # Computation
    # ------------------------------------------------------------------

    def build_extra_action_buttons(self, layout: Any) -> None:
        """Save as model...: the curve on screen kept, to predict the rows of a table with it."""
        self.add_save_model_button(layout)

    def read_series(self, row: Any, name: str) -> Any:
        """x and y, and the columns and table they come from - a model kept from the fit reads that x column."""
        x_values, y_values = self.series_xy(row, name)
        sql = str(row_value(row, "sql_query", "query", "sql", default=""))
        return x_values, y_values, source_names(sql, name)

    def compute_series(self, name: str, data: tuple[Any, ...], settings: tuple[str, dict[str, Any]]) -> RegressionResult:
        model, params = settings
        x_values, y_values, *source = data
        result = self._fit_one(name, x_values, y_values, model, params)
        if source and result.fitted is not None:
            x_column, y_column, table = source[0]
            result.fitted = RegressionModel(y_column, x_column, result.fitted, _KIND[model],
                                            summary=dict(result.metadata), source_table=table)
        else:
            result.fitted = None
        return result

    def format_results(self, results: Sequence[Any], /) -> str:
        self.remember_models([result.fitted for result in results if getattr(result, "fitted", None) is not None])
        return super().format_results(results)

    def _fit_one(
        self,
        name: str,
        x_values: np.ndarray,
        y_values: np.ndarray,
        model: str,
        params: Mapping[str, Any],
    ) -> RegressionResult:
        fitted = fit_regression(
            _KIND[model],
            x_values,
            y_values,
            RegressionSettings(
                max_trials=int(params.get("max_trials", 100)),
                inlier_threshold=float(params.get("inlier_threshold", 0.0)),
                epsilon=float(params.get("epsilon", 1.35)),
                alpha=float(params.get("alpha", 0.0001)),
                increasing=str(params.get("increasing", "auto")),
                n_estimators=int(params.get("n_estimators", 100)),
                max_depth=int(params.get("max_depth", 0)),
                learning_rate=float(params.get("learning_rate", 0.1)),
                min_leaf=int(params.get("min_leaf", 1)),
                c=float(params.get("c", 1.0)),
                tube=float(params.get("tube", 0.1)),
                gamma=float(params.get("gamma", 0.0)),
                neighbors=int(params.get("neighbors", 5)),
                weights=str(params.get("weights", "uniform")),
                tune=bool(params.get("tune", False)),
                norm=str(params.get("norm", "bisquare")),
                quantile=float(params.get("quantile", 0.5)),
            ),
        )
        return RegressionResult(
            source_name=name,
            result_name=f"{name} - {model}",
            model=model,
            x=fitted.x,
            y=fitted.y,
            metadata=fitted.details,
            fitted=fitted.estimator,
        )

    # ------------------------------------------------------------------
    # Where the result is drawn
    # ------------------------------------------------------------------

    def resolve_target_axis_id(
        self,
        selected_axis_id: int,
        results: Sequence[Any],
    ) -> int:
        model = self.current_model()
        axis_id = self.resolve_destination_axis(
            selected_axis_id,
            chart_type="Scatter Plot",
            title=model,
            figure_name=self.result_figure_name(results, model),
            options={"grid": True, "linestyle": "-", "marker": ""},
        )
        return axis_id

    # ------------------------------------------------------------------
    # Results
    # ------------------------------------------------------------------

    RESULT_TABLE_PREFIX = 'Regression'
    RESULT_TABLE_VARIANT = 'model'

    RESULT_COLUMNS = (("Series", "left"), ("Model", "left"), ("Points", "right"), ("R²", "right"),
                      ("Detail", "left"))

    def how_to_read(self, results: Sequence[RegressionResult]) -> list[str]:
        result = results[0]
        return [reading_guide.r_squared((result.metadata or {}).get("r2"), y=result.source_name)]

    def result_row(self, result: RegressionResult) -> tuple[str, ...]:
        r2 = report_html.format_number(result.metadata["r2"]) if "r2" in result.metadata else "&mdash;"
        return (result.source_name, result.model, report_html.format_number(result.y.size, digits=0), r2,
                self.details(result.metadata, leave_out=("r2",)))

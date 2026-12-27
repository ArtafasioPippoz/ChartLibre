"""Numerical derivative and integral of a chart series.

Both halves of calculus in one dialog, because they are the same conversation
about the same series and neither is much use without the other: you
differentiate to find where a signal turns, and integrate to find how much of
it there was.

Two things are deliberately built in rather than left as steps the user is
expected to remember first.

**Smoothing, inside the derivative.**  Differentiation amplifies noise - that
is not a caveat, it is the whole difficulty of doing it numerically.  A
finite difference divides by a small dx, so noise of size e on neighbouring
points becomes noise of size 2e/dx on the result; halve the sampling interval
and the noise doubles.  Offering a raw ``np.gradient`` and trusting people to
smooth first produces a spiky mess that looks like data.  Savitzky-Golay is
therefore the default: it fits a low-order polynomial over a window and
differentiates *that*, so smoothing and differentiating happen in one step
rather than as two the user can get the order of wrong.

**Baseline subtraction, inside the integral.**  The area under a peak means
nothing if the signal does not return to zero: a constant offset contributes
offset x width to the result, which for a broad peak on a raised baseline is
most of the answer.  So the integral offers to remove a baseline first.

Peak finding lives next door in ``series_peaks_dialog``; find a peak there,
read its bounds, integrate between them here.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from PySide6.QtGui import QStandardItemModel

from app import SVG
from app.analysis import calculus as calc
from app.analysis import complex_study, surface_study
from app.analysis import symbolic_calculus as symbolic
from app.data.repo.function_sql import FunctionQuery, GridRange, function_sql, parse_function_sql
from app.data_operations import calculus_panels as drawing
from app.data_operations import calculus_report
from app.data_operations.calculus_panels import Panel
from app.functions import complex_field
from app.utils.logger import applogger
from app.plugin_api import reading_guide
from app.plugin_api.data_operations.dialog_base import (
    DataOperationDialogBase,
    OperationModel,
    ResultSeriesSpec,
)
from app.plugin_api.data_operations.parameter_spec import (
    BoolParam,
    ChoiceParam,
    FloatParam,
    IntParam,
    TextParam,
)
from app.plugin_api.data_operations.results import TableResult
from app.utils import report_html
from app.utils.i18n import _

# --- Models -----------------------------------------------------------

DERIV_SAVGOL = "Derivative (Savitzky-Golay)"
DERIV_GRADIENT = "Derivative (finite difference)"
DERIV_SPLINE = "Derivative (spline)"
INTEGRAL_CUMULATIVE = "Integral (cumulative)"
INTEGRAL_DEFINITE = "Integral (total area)"

#: A series with a z role gets two more entries in the same combo, rather
#: than a second model list gated on the selection: a data-driven list is
#: what makes a *third* one (curl/divergence, once vector fields - x, y, u,
#: v - are in scope) a matter of adding another string here later, not a new
#: branch of dialog. Picking one of these on a series with no z role simply
#: fails per-row with a clear error (see compute_results), the same way
#: every other row-level mismatch here already does.
DERIV_GRADIENT_SURFACE = "Derivative (surface gradient)"
#: SymPy's, of the formula: only for a series drawn from a stored function, of x, of x and y, or complex. With
#: "Function study" ticked they draw the function's study instead, an axis for each thing chosen.
DERIV_ANALYTIC = "Analytic derivative (SymPy)"
INTEGRAL_ANALYTIC = "Analytic integral, antiderivative (SymPy)"
INTEGRAL_VOLUME_SURFACE = "Integral (surface volume)"
SURFACE_OPERATOR = "Surface operators (Laplacian, divergence, curl...)"


@dataclass(frozen=True, slots=True, kw_only=True)
class CalculusModel(OperationModel):
    #: "derivative" or "integral".
    kind: str
    #: Works on a surface (a series with a z role) rather than on y(x).
    surface: bool = False


#: The calculations offered, in combo order.
CALCULUS_MODELS: dict[str, CalculusModel] = {
    DERIV_SAVGOL: CalculusModel(
        doc_title="Savitzky-Golay filter",
        doc_url="https://en.wikipedia.org/wiki/Savitzky%E2%80%93Golay_filter",
        kind="derivative",
    ),
    DERIV_GRADIENT: CalculusModel(
        doc_title="Finite difference",
        doc_url="https://en.wikipedia.org/wiki/Finite_difference",
        kind="derivative",
    ),
    DERIV_SPLINE: CalculusModel(
        doc_title="Smoothing spline",
        doc_url="https://en.wikipedia.org/wiki/Smoothing_spline",
        kind="derivative",
    ),
    DERIV_ANALYTIC: CalculusModel(
        doc_title="Derivative",
        doc_url="https://en.wikipedia.org/wiki/Derivative",
        kind="derivative",
    ),
    DERIV_GRADIENT_SURFACE: CalculusModel(
        doc_title="Gradient",
        doc_url="https://en.wikipedia.org/wiki/Gradient",
        kind="derivative",
        surface=True,
    ),
    SURFACE_OPERATOR: CalculusModel(
        doc_title="Vector calculus identities",
        doc_url="https://en.wikipedia.org/wiki/Vector_calculus_identities",
        kind="derivative",
        surface=True,
    ),
    INTEGRAL_CUMULATIVE: CalculusModel(
        doc_title="Trapezoidal rule",
        doc_url="https://en.wikipedia.org/wiki/Trapezoidal_rule",
        kind="integral",
    ),
    INTEGRAL_DEFINITE: CalculusModel(
        doc_title="Simpson's rule",
        doc_url="https://en.wikipedia.org/wiki/Simpson%27s_rule",
        kind="integral",
    ),
    INTEGRAL_ANALYTIC: CalculusModel(
        doc_title="Antiderivative",
        doc_url="https://en.wikipedia.org/wiki/Antiderivative",
        kind="integral",
    ),
    INTEGRAL_VOLUME_SURFACE: CalculusModel(
        doc_title="Simpson's rule",
        doc_url="https://en.wikipedia.org/wiki/Simpson%27s_rule",
        kind="integral",
        surface=True,
    ),
}

ANALYTIC = (DERIV_ANALYTIC, INTEGRAL_ANALYTIC)
#: What the selected series draws: a function of x, of x and y, a complex one, or no stored function.
CURVE, SURFACE, COMPLEX, NO_FUNCTION = "curve", "surface", "complex", "points"

#: The one-dimensional integrals of points: the models the baseline choice applies to.
INTEGRALS = tuple(
    name for name, model in CALCULUS_MODELS.items()
    if model.kind == "integral" and not model.surface and name not in ANALYTIC
)


def _studies(values: Mapping[str, Any], *kinds: str) -> bool:
    """The function study is asked for, of a function of one of *kinds* (any, without them)."""
    return values.get("model") in ANALYTIC and bool(values.get("full_study")) and (
        not kinds or (values.get("source_kind") or CURVE) in kinds)


def _derives(values: Mapping[str, Any], model: str, *kinds: str) -> bool:
    """One analytic result is asked for (no study): *model*, of a function of one of *kinds*."""
    return values.get("model") == model and not values.get("full_study") \
        and (values.get("source_kind") or CURVE) in kinds


def _picks_operator(values: Mapping[str, Any]) -> bool:
    return values.get("model") == SURFACE_OPERATOR or _derives(values, DERIV_ANALYTIC, SURFACE)


def _needs_field(values: Mapping[str, Any]) -> bool:
    """The divergence or the curl is asked for: the field's second component is needed."""
    if _studies(values, SURFACE):
        return bool(values.get("axis_divergence") or values.get("axis_curl"))
    return _picks_operator(values) and values.get("operator") in surface_study.FIELD_OPERATORS


# Re-exported from the base so this module's callers and tests can name them
# without reaching through the class.
DEST_SAME_AXIS = DataOperationDialogBase.DEST_SAME_AXIS
DEST_NEW_AXIS = DataOperationDialogBase.DEST_NEW_AXIS
DEST_NEW_FIGURE = DataOperationDialogBase.DEST_NEW_FIGURE

# The baseline choices are the engine's; re-exported for callers and tests.
BASELINE_NONE = calc.BASELINE_NONE
BASELINE_MINIMUM = calc.BASELINE_MINIMUM
BASELINE_ENDPOINTS = calc.BASELINE_ENDPOINTS

#: The engine's name for each one-dimensional derivative.
_DERIVATIVE_METHOD: dict[str, str] = {
    DERIV_SAVGOL: calc.DERIVATIVE_SAVGOL,
    DERIV_GRADIENT: calc.DERIVATIVE_GRADIENT,
    DERIV_SPLINE: calc.DERIVATIVE_SPLINE,
}

_SUPERSCRIPTS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _power(order: int) -> str:
    """The exponent of d^n y / dx^n: nothing for the first, ², ³..."""
    return "" if int(order) <= 1 else str(int(order)).translate(_SUPERSCRIPTS)


def _integral_sign(order: int) -> str:
    """∫y dx, ∫∫y dx² (twice), ∫∫∫y dx³."""
    return f"{'∫' * max(1, int(order))}y dx{_power(order)}"


@dataclass(slots=True)
class CalculusResult(TableResult):
    """Derivative or integral of one source series."""

    source_name: str
    result_name: str
    model: str
    x: np.ndarray
    y: np.ndarray
    #: Set only for the definite integral, which produces one number rather
    #: than a curve. Kept separate from ``y`` so the report can show it without
    #: the chart having to special-case a one-point series.
    total: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    #: Set only for the surface gradient: ``x``/``y`` are then the flattened
    #: grid's own coordinates (not a curve's x and a computed y), and ``z``
    #: is the gradient magnitude at each of them. ``dz_dx``/``dz_dy`` carry
    #: the two components separately, for a report that wants more than the
    #: magnitude the chart draws.
    z: np.ndarray | None = None
    dz_dx: np.ndarray | None = None
    dz_dy: np.ndarray | None = None
    #: An exact result's stored function (sympy_store's row), and the series' function query it is drawn on.
    function: dict[str, Any] | None = None
    query: FunctionQuery | None = None
    #: A function study, for its report: the formulas and the points.
    study: dict[str, Any] | None = None
    #: A function study's axes; None for a result drawn as one series.
    panels: list[Panel] | None = None

    def to_df(self) -> pd.DataFrame:
        if self.z is not None:
            data: dict[str, np.ndarray] = {"x": self.x, "y": self.y, "z": self.z}
            if self.dz_dx is not None:
                data["dz_dx"] = self.dz_dx
            if self.dz_dy is not None:
                data["dz_dy"] = self.dz_dy
            return pd.DataFrame(data)
        return pd.DataFrame({"x": self.x, "y": self.y})


@dataclass(frozen=True, slots=True)
class _Derived:
    """A formula derived from the series' one."""

    #: To compute with, and to read (without the library's numerical guards).
    text: str
    written: str
    #: Added to the function's name (_d1), and how the quantity is written (d²y/dx²).
    suffix: str
    label: str


def _kind_of(function: tuple[Mapping[str, Any], list[str], FunctionQuery]) -> str:
    stored, _parameters, query = function
    if query.y is None:
        return CURVE
    return COMPLEX if complex_field.unwrap(str(stored["code_string"])) is not None else SURFACE


class SeriesCalculusDialog(DataOperationDialogBase):
    """Differentiate or integrate a chart series."""

    #: Where the result goes: the Charts tab's "Draw on".
    DESTINATIONS = (DEST_SAME_AXIS, DEST_NEW_AXIS, DEST_NEW_FIGURE)
    DEFAULT_DESTINATION = DEST_NEW_AXIS

    MODELS = CALCULUS_MODELS
    MODEL_TOOLTIP = "Choose the calculation."

    Name: str = "Calculus and function study"
    Description = "Derivative and integral of a series, or the full study of a function"

    #: Computed on a worker thread: see DataOperationDialogBase.evaluate.
    RUN_IN_BACKGROUND = True

    # Every model here treats the series as y = f(x), so the points have to be
    # in x order and single-valued. Both are repaired and reported.
    INPUT_REQUIRES_SORTED_X = True
    INPUT_REQUIRES_UNIQUE_X = True
    # A derivative needs a point either side of the one it is estimating.
    INPUT_MINIMUM_POINTS = 3

    PARAMS = (
        ChoiceParam(
            "operator",
            "Operator",
            tooltip="What is drawn over x and y. Divergence and curl are those of the field (f, v): this function "
                    "and the one written below.",
            choices=(
                ("Laplacian", surface_study.LAPLACIAN),
                ("Gradient magnitude", surface_study.GRADIENT),
                ("Partial derivative in x", surface_study.DX),
                ("Partial derivative in y", surface_study.DY),
                ("Second derivative in x", surface_study.DXX),
                ("Second derivative in y", surface_study.DYY),
                ("Mixed derivative", surface_study.DXY),
                ("Hessian determinant", surface_study.HESSIAN),
                ("Divergence of (f, v)", surface_study.DIVERGENCE),
                ("Curl of (f, v)", surface_study.CURL),
            ),
            default_value=surface_study.LAPLACIAN,
            visible_if=_picks_operator,
        ),
        TextParam(
            "field_v",
            "v(x, y)",
            tooltip="The field's second component, as a formula of x and y; the first is the series' function.",
            placeholder="x*y",
            visible_if=_needs_field,
        ),
        IntParam(
            "window",
            "Smoothing window",
            tooltip=(
                "Points per polynomial fit. Larger smooths more and rounds "
                "sharp features; must exceed the polynomial order."
            ),
            default_value=11,
            minimum=3,
            maximum=9999,
            odd_only=True,
            visible_for={"model": (DERIV_SAVGOL,)},
        ),
        IntParam(
            "polyorder",
            "Polynomial order",
            tooltip="Order of the polynomial fitted over each window.",
            default_value=3,
            minimum=1,
            maximum=9,
            visible_for={"model": (DERIV_SAVGOL,)},
        ),
        IntParam(
            "order",
            "Derivative order",
            tooltip="1 for the slope, 2 for the curvature, 3 and more for the derivative of that.",
            default_value=1,
            minimum=1,
            maximum=4,
            visible_if=lambda values: values.get("model") in (DERIV_SAVGOL, DERIV_GRADIENT, DERIV_SPLINE)
            or _derives(values, DERIV_ANALYTIC, CURVE, COMPLEX),
        ),
        IntParam(
            "integral_order",
            "Integral order",
            tooltip="1 for the integral, 2 for the integral of the integral (the double integral of y(x)), and so on.",
            default_value=1,
            minimum=1,
            maximum=3,
            visible_if=lambda values: values.get("model") == INTEGRAL_CUMULATIVE
            or _derives(values, INTEGRAL_ANALYTIC, CURVE, COMPLEX),
        ),
        ChoiceParam(
            "integral_over",
            "Integrate over",
            tooltip="The variable of the antiderivative of f(x, y), or both.",
            choices=(("x and y", "xy"), ("x", "x"), ("y", "y")),
            visible_if=lambda values: _derives(values, INTEGRAL_ANALYTIC, SURFACE),
        ),
        IntParam(
            "smoothing",
            "Spline smoothing",
            tooltip=(
                "0 interpolates every point exactly; larger values allow the "
                "spline to depart from noisy data."
            ),
            default_value=0,
            minimum=0,
            maximum=1_000_000,
            visible_for={"model": (DERIV_SPLINE,)},
        ),
        ChoiceParam(
            "baseline",
            "Baseline",
            tooltip=(
                "Removed before integrating. Without this, a raised baseline "
                "contributes its offset times the width to the area."
            ),
            choices=(
                ("None", BASELINE_NONE),
                ("Subtract minimum", BASELINE_MINIMUM),
                ("Straight line between endpoints", BASELINE_ENDPOINTS),
            ),
            visible_for={"model": INTEGRALS},
        ),
        BoolParam(
            "simpson",
            "Simpson's rule",
            tooltip=(
                "More accurate on smooth data than the trapezoidal rule. "
                "Assumes the curve is well approximated by parabolas."
            ),
            default_value=False,
            visible_for={"model": (INTEGRAL_DEFINITE,)},
        ),
        BoolParam(
            "symbolic",
            "Exact for a stored function",
            tooltip=(
                "A series drawn from a stored SymPy function is integrated, or differentiated, as a formula "
                "rather than from its points. Off: as any series."
            ),
            default_value=True,
            visible_for={"model": (INTEGRAL_DEFINITE, INTEGRAL_VOLUME_SURFACE, DERIV_GRADIENT_SURFACE,
                                   SURFACE_OPERATOR)},
        ),
        BoolParam(
            "full_study",
            "Function study",
            tooltip=(
                "Draws the function with its maxima, minima, inflections, zeros and asymptotes, and the axes "
                "chosen below; the report has the formulas, domain, symmetries, limits and the rest. Off: only "
                "the derivative, or the integral, is drawn."
            ),
            default_value=False,
            visible_for={"model": ANALYTIC},
        ),
        *(BoolParam(name, label, default_value=ticked, section="Axes to draw",
                    visible_if=lambda values, kinds=kinds: _studies(values, *kinds))
          for name, label, ticked, kinds in (
              ("axis_function", "The function, its points marked", True, (CURVE, SURFACE, COMPLEX)),
              ("axis_first", "First derivative", True, (CURVE, COMPLEX)),
              ("axis_second", "Second derivative", True, (CURVE, COMPLEX)),
              ("axis_integral", "Antiderivative", True, (CURVE, COMPLEX)),
              ("axis_dx", "Partial derivative in x", True, (SURFACE,)),
              ("axis_dy", "Partial derivative in y", True, (SURFACE,)),
              ("axis_gradient", "Gradient magnitude", False, (SURFACE,)),
              ("axis_laplacian", "Laplacian", True, (SURFACE,)),
              ("axis_hessian", "Hessian determinant", False, (SURFACE,)),
              ("axis_divergence", "Divergence of (f, v)", False, (SURFACE,)),
              ("axis_curl", "Curl of (f, v)", False, (SURFACE,)),
          )),
        BoolParam(
            "from_start",
            "Zero at the start of the interval",
            tooltip="Off: the antiderivative with its constant 0. On: the integral from the start of the interval "
                    "to x, the area so far.",
            default_value=False,
            visible_if=lambda values: _derives(values, INTEGRAL_ANALYTIC, CURVE)
            or (_studies(values, CURVE) and bool(values.get("axis_integral"))),
        ),
        BoolParam(
            "study_complex",
            "Complex plane: poles and residues",
            tooltip="The function with x complex: its zeros, poles with their order and residue, essential "
                    "singularities and branch points.",
            default_value=False,
            visible_if=lambda values: _studies(values, CURVE),
        ),
        IntParam(
            "study_order",
            "Derivatives listed",
            tooltip="The report writes the formulas of f'(x), f''(x)... up to this order.",
            default_value=2,
            minimum=1,
            maximum=4,
            visible_if=lambda values: _studies(values, CURVE),
        ),
        BoolParam(
            "study_range",
            "Choose the interval",
            tooltip="Off: the study runs over the series' own x range.",
            default_value=False,
            visible_if=lambda values: _studies(values, CURVE),
        ),
        FloatParam(
            "study_from",
            "From x",
            default_value=-10.0,
            decimals=4,
            visible_if=lambda values: _studies(values, CURVE) and bool(values.get("study_range")),
        ),
        FloatParam(
            "study_to",
            "To x",
            default_value=10.0,
            decimals=4,
            visible_if=lambda values: _studies(values, CURVE) and bool(values.get("study_range")),
        ),
    )

    Icon = SVG.CALCULUS
    Keywords: str = "calcolo derivative derivata integral integrale differentiate integrate area slope pendenza"
    Goals: ClassVar[list[str]] = ["signal"]
    Category: str = "Curves"
    Order: int = 72

    WINDOW_SIZE = (760, 640)
    SELECTS_ALL_SERIES = True

    # ------------------------------------------------------------------
    # Computation
    # ------------------------------------------------------------------

    #: What the selected series draws (CURVE...), as the parameters' rules read it.
    _source_kind: str = ""

    def parameter_context(self) -> Mapping[str, Any]:
        return {**super().parameter_context(), "source_kind": self._source_kind}

    def connect_operation_signals(self) -> None:
        super().connect_operation_signals()
        self.series_selector.selection_changed.connect(lambda *_args: self._refresh_visibility())
        if self.source_chart_radio is not None:
            self.source_chart_radio.toggled.connect(lambda *_args: self._refresh_visibility())

    def _refresh_visibility(self, *_ignored: Any) -> None:
        """The analytic models are offered for a stored function only, and are then the ones to start from."""
        kind = self._selected_kind()
        if kind != self._source_kind:
            self._source_kind = kind
            items = self.model_combo.model()
            for model in ANALYTIC:
                if isinstance(items, QStandardItemModel) and (index := self.model_combo.findText(model)) >= 0:
                    items.item(index).setEnabled(kind != NO_FUNCTION)
            model = self.current_model()
            if kind == NO_FUNCTION and model in ANALYTIC:
                self.model_combo.setCurrentText(DERIV_SAVGOL)
            elif kind != NO_FUNCTION and model == DERIV_SAVGOL:
                self.model_combo.setCurrentText(DERIV_ANALYTIC)
        super()._refresh_visibility()

    def _selected_kind(self) -> str:
        """What the first selected series that draws a stored function draws; NO_FUNCTION for points."""
        if self.reads_table():
            return NO_FUNCTION
        for row in self.series_selector.selected_series():
            found = self._function_of_row(row)
            if found is not None:
                return _kind_of(found)
        return NO_FUNCTION

    def read_series(self, row: Any, name: str) -> Any:
        self._stored_function_of(row, name)
        if self.current_model() in ANALYTIC:
            return None  # the formula is all it needs
        if CALCULUS_MODELS[self.current_model()].surface:
            return self.series_grid_xyz(row, name)
        return self.series_xy(row, name)

    def _stored_function_of(self, row: Any, name: str) -> None:
        """The stored function a series draws, kept for compute_series (a worker: no repository there).

        Only a formula (not code), trusted on this computer - sympify reads its text, which runs it - of x alone,
        or of x and y for a surface model.
        """
        from app.data_operations import sympy_store

        functions = self.__dict__.setdefault("_series_functions", {})
        # The project's functions, for the calls in a formula (read here, on the GUI thread).
        self._project_functions = sympy_store.functions_by_name(self._repo)
        self._result_stem = self.output_stem()  # read here, on the GUI thread: the worker reads no widget
        functions.pop(name, None)
        found = self._function_of_row(row)
        model = self.current_model()
        if found is not None and (model in ANALYTIC or (found[2].y is not None) == CALCULUS_MODELS[model].surface):
            functions[name] = found
            symbolic.remember_integrals(str(found[0].get("integrals", "")))

    def _function_of_row(self, row: Any) -> tuple[Mapping[str, Any], list[str], FunctionQuery] | None:
        """(the stored formula, its parameters, the query) a series draws; None for points, code or an untrusted one."""
        from app.data_operations import sympy_store

        query = parse_function_sql(str(row["sql_query"] or ""))
        stored = sympy_store.get(self._repo, query.name) if query is not None else None
        if query is None or stored is None or str(stored.get("source_type", "")).lower() != "expression":
            return None
        info = sympy_store.payload(stored)
        if int(info["ndim"]) > (1 if query.y is None else 2) or not sympy_store.is_trusted(info):
            return None
        return stored, list(info["params"]), query

    def compute_series(
        self, name: str, data: Any, settings: tuple[str, dict[str, Any]]
    ) -> CalculusResult:
        model, params = settings
        function = getattr(self, "_series_functions", {}).get(name)
        if model in ANALYTIC:
            if function is None:
                raise ValueError(_("The analytic derivative and integral need a series drawn from a stored function "
                                   "(a formula), not points."))
            if params.get("full_study"):
                return self._compute_study(name, model, params, function)
            return self._compute_analytic(name, model, params, function)
        if CALCULUS_MODELS[model].surface:
            return self._compute_surface(name, data, model, params, function)
        x_values, y_values = data
        if model == INTEGRAL_DEFINITE and function is not None and params.get("symbolic", True) \
                and str(params.get("baseline", BASELINE_NONE)) == BASELINE_NONE:
            try:
                return self._exact_area(name, x_values, *function)
            except (ValueError, TypeError, ArithmeticError) as exc:
                applogger.warning(f"{name}: computed from the points - {exc}")  # no closed form: as any series
        return self._compute_one(name, x_values, y_values, model, params)

    def _exact_area(self, name: str, x_values: np.ndarray, stored: Mapping[str, Any], parameters: list[str],
                    query: FunctionQuery) -> CalculusResult:
        expression, start, stop = str(stored["code_string"]), float(x_values[0]), float(x_values[-1])
        total, exact = symbolic.definite(expression, parameters, query.parameters, start, stop,
                                         functions=self._project_functions)
        return CalculusResult(
            source_name=name, result_name=f"{name} - area", model=INTEGRAL_DEFINITE, x=np.array([start, stop]),
            y=np.array([total, total]), total=total,
            metadata={"symbolic": f"∫ {expression} dx from a_ to b_ = {exact}"})

    # --- The analytic models --------------------------------------------

    def _derived(self, function: Any, quantity: str, params: Mapping[str, Any], order: int = 1) -> _Derived:
        """*quantity* of the series' formula: "derivative", "integral", or an operator of surface_study."""
        stored, parameters, query = function
        expression, functions = str(stored["code_string"]), self._project_functions
        kind = _kind_of(function)

        def result(suffix: str, label: str, text: str, written: Callable[[], str]) -> _Derived:
            try:
                readable = written()
            except Exception:  # noqa: BLE001 - only how it reads: the formula computed with says the same
                readable = text
            return _Derived(text, readable, suffix, label)

        if quantity in surface_study.OPERATORS:
            other = self._second_component(quantity, params)

            def operator(readable: bool) -> str:
                return surface_study.formula(quantity, expression, parameters, other=other, readable=readable,
                                             functions=functions)

            return result(f"_{quantity}", surface_study.OPERATORS[quantity], operator(False), lambda: operator(True))
        if kind == COMPLEX:
            inner, part = complex_field.unwrap(expression) or (expression, complex_field.MODULUS)
            if quantity == "derivative":
                return result(f"_d{order}", f"f{'′' * order}(z)", complex_field.wrap(
                    symbolic.derivative(inner, parameters, order, on_plane=True, functions=functions), part),
                    lambda: drawing.in_z(symbolic.written(inner, parameters, order=order, on_plane=True,
                                                          functions=functions)))
            text = symbolic.primitive(inner, parameters, variables=("x",) * order, on_plane=True, functions=functions)
            return result("_int" if order == 1 else f"_int{order}", f"{'∫' * order}f(z) dz{_power(order)}",
                          complex_field.wrap(text, part),
                          lambda: drawing.in_z(symbolic.written(text, parameters, functions=functions)))
        if quantity == "derivative":
            power = _power(order)
            return result(f"_d{order}", f"d{power}y/dx{power}",
                          symbolic.derivative(expression, parameters, order, functions=functions),
                          lambda: symbolic.written(expression, parameters, order=order, functions=functions))
        interval = float(query.x.start), float(query.x.stop)
        if kind == CURVE:
            suffix, label = "_int" if order == 1 else f"_int{order}", _integral_sign(order)
            text = symbolic.checked_primitive(expression, parameters, query.parameters, interval,
                                              variables=("x",) * order, from_start=bool(params.get("from_start")),
                                              functions=functions)
        else:
            over = str(params.get("integral_over") or "xy")
            suffix, label = f"_int_{over}", "∬f dx dy" if over == "xy" else f"∫f d{over}"
            text = symbolic.checked_primitive(expression, parameters, query.parameters, interval,
                                              variables=tuple(over),
                                              across=(float(query.y.start), float(query.y.stop)), functions=functions)
        return result(suffix, label, text, lambda: symbolic.written(text, parameters, functions=functions))

    @staticmethod
    def _second_component(operator: str, params: Mapping[str, Any]) -> str:
        """v(x, y), which only the divergence and the curl of (f, v) need."""
        other = str(params.get("field_v") or "").strip()
        if operator in surface_study.FIELD_OPERATORS and not other:
            raise ValueError(_("The divergence and the curl need the field's second component, v(x, y)."))
        return other

    def _stored_as(self, function: Any, derived: _Derived) -> dict[str, Any]:
        """*derived* as a stored function of the same parameters, named as the Charts tab's Result name says, when
        one is typed; else after the function (Curve_d1)."""
        stored = function[0]
        stem = getattr(self, "_result_stem", "") or stored["function_name"]
        return {**dict(stored), "function_name": f"{stem}{derived.suffix}", "code_string": derived.text,
                "description": f"{derived.label} of {stored['function_name']}"}

    def _values(self, text: str, function: Any, query: FunctionQuery) -> tuple[np.ndarray, np.ndarray, Any]:
        """(x, y, None), or (x, y, z) for a function of x and y, at the points the series draws."""
        parameters, functions, x = function[1], self._project_functions, drawing.grid_values(query.x)
        with np.errstate(all="ignore"):
            if query.y is None:
                return x, symbolic.evaluate(text, parameters, query.parameters, x, functions=functions), None
            x_grid, y_grid = (grid.ravel() for grid in np.meshgrid(x, drawing.grid_values(query.y)))
            return x_grid, y_grid, symbolic.evaluate2d(text, parameters, query.parameters, x_grid, y_grid,
                                                       functions=functions)

    def _compute_analytic(self, name: str, model: str, params: Mapping[str, Any], function: Any) -> CalculusResult:
        """The derivative or the antiderivative of the series' formula: a stored function of its own, drawn live."""
        kind, query = _kind_of(function), function[2]
        if model == INTEGRAL_ANALYTIC:
            derived = self._derived(function, "integral", params,
                                    1 if kind == SURFACE else int(params.get("integral_order", 1)))
        elif kind == SURFACE:
            derived = self._derived(function, str(params.get("operator") or surface_study.LAPLACIAN), params)
        else:
            derived = self._derived(function, "derivative", params, int(params.get("order", 1)))
        x, y, z = self._values(derived.text, function, query)
        running = model == INTEGRAL_ANALYTIC and kind == CURVE and params.get("from_start")
        return CalculusResult(
            source_name=name, result_name=f"{name} - {derived.label}", model=model, x=x, y=y, z=z,
            total=float(y[-1]) if running else None, function=self._stored_as(function, derived), query=query,
            metadata={"symbolic": derived.text, "written": derived.written, "label": derived.label})

    # --- The function study ---------------------------------------------

    def _compute_study(self, name: str, model: str, params: Mapping[str, Any], function: Any) -> CalculusResult:
        """The study of the series' function, for the report, and its axes: the ones ticked."""
        stored, _parameters, query = function
        kind = _kind_of(function)
        if kind == CURVE and params.get("study_range"):
            start, stop = float(params["study_from"]), float(params["study_to"])
            if not start < stop:
                raise ValueError(_("The interval must start before it ends."))
            spacing = query.x.spacing if start > 0 else GridRange().spacing
            query = replace(query, x=replace(query.x, start=start, stop=stop, spacing=spacing))
            function = (stored, _parameters, query)
        job = self._curve_study if kind == CURVE else self._surface_study
        try:
            study = job(name, params, function)
        except Exception as exc:  # noqa: BLE001 - SymPy fails in many ways: the axes are still good
            applogger.warning(f"{name}: no function study - {exc}")
            study = {"missing": _("No function study: {reason}").format(reason=exc)}
        x, y, z = self._values(str(stored["code_string"]), function, query)
        study["not_drawn"] = missing = []
        wanted = [("derivative", 1, "axis_first"), ("derivative", 2, "axis_second"), ("integral", 1, "axis_integral")] \
            if kind != SURFACE else [(operator, 1, f"axis_{operator}") for operator in (
                surface_study.DX, surface_study.DY, surface_study.GRADIENT, surface_study.LAPLACIAN,
                surface_study.HESSIAN, surface_study.DIVERGENCE, surface_study.CURL)]
        panels = [self._function_panel(name, study, query, stored, kind, y if z is None else z)] \
            if params.get("axis_function", True) else []
        for quantity, order, tick in wanted:
            if not params.get(tick):
                continue
            try:
                panels.append(self._derived_panel(name, study, self._derived(function, quantity, params, order),
                                                  function, query))
            except Exception as exc:  # noqa: BLE001 - one that has no closed form leaves the others
                label = surface_study.OPERATORS.get(quantity) \
                    or ("∫f" if quantity == "integral" else f"f{'′' * order}")
                applogger.warning(f"{name}: {label} not drawn - {exc}")
                missing.append((label, str(exc)))
        return CalculusResult(source_name=name, result_name=f"{name} - study", model=model, x=x, y=y, z=z,
                              study=study, panels=panels)

    def _function_panel(self, name: str, study: Mapping[str, Any], query: FunctionQuery, stored: Mapping[str, Any],
                        kind: str, values: np.ndarray) -> Panel:
        """f itself, with what the study found marked on it."""
        panel = Panel(title=name, y_label="f(x)", name=name, function_name=str(stored["function_name"]), query=query)
        if kind == CURVE:
            points, asymptotes = study.get("points", ()), study.get("asymptotes", ())
            level = [float(line.split("=")[1]) for of, line, _where in asymptotes
                     if of == "horizontal" and re.fullmatch(r"y = -?[\d.]+", line)]
            view = drawing.view_of(values, also=[*(point[1] for point in points), *level])
            if any(of == "vertical" for of, *_rest in asymptotes):
                panel.options = drawing.limits(view)
            panel.marks = drawing.asymptote_marks(asymptotes, (float(query.x.start), float(query.x.stop)), view) \
                + drawing.point_marks(points)
            return panel
        panel.y_label, panel.levels = "Im z" if kind == COMPLEX else "y", drawing.levels(values)
        panel.x_label = "Re z" if kind == COMPLEX else "x"
        names = calculus_report.kind_names()
        if kind == COMPLEX and study.get("complex") is not None:
            plane = study["complex"]
            found = [(at.at.real, at.at.imag, at.kind, names[at.kind]) for at in plane.singularities]
            found += [(at.real, at.imag, "zero", names["zero"]) for at, _times in plane.zeros]
        else:
            found = [(at.x, at.y, at.kind, names[at.kind]) for at in study.get("critical", ((), True))[0]]
        assert query.y is not None
        panel.options = {"annotations": drawing.map_notes([
            note for note in found if query.x.start <= note[0] <= query.x.stop
            and query.y.start <= note[1] <= query.y.stop])}
        return panel

    def _derived_panel(self, name: str, study: Mapping[str, Any], derived: _Derived, function: Any,
                       query: FunctionQuery) -> Panel:
        """A derivative, the antiderivative or an operator: the function to store, on an axis of its own."""
        stored = self._stored_as(function, derived)
        kind = _kind_of(function)
        _x, y, z = self._values(derived.text, function, query)
        if not np.isfinite(y if z is None else z).any():
            raise ValueError(_("it has no real values here"))
        panel = Panel(title=f"{name}: {derived.label}", y_label=derived.label, name=f"{name} - {derived.label}",
                      function_name=str(stored["function_name"]), query=query, function=stored)
        if kind != CURVE:
            panel.x_label, panel.y_label = ("Re z", "Im z") if kind == COMPLEX else ("x", "y")
            panel.levels = drawing.levels(z)
            return panel
        vertical = [line for line in study.get("asymptotes", ()) if line[0] == "vertical"]
        if vertical:
            view = drawing.view_of(y)
            panel.options = drawing.limits(view)
            panel.marks = drawing.asymptote_marks(vertical, (float(query.x.start), float(query.x.stop)), view)
        return panel

    def _compute_surface(self, name: str, data: Any, model: str, params: Mapping[str, Any],
                         function: Any) -> CalculusResult:
        """A surface's operator or volume: the formula's when there is one, else the grid's."""
        exact = function is not None and params.get("symbolic", True)
        if model == SURFACE_OPERATOR:
            operator = str(params.get("operator") or surface_study.LAPLACIAN)
            other = self._second_component(operator, params)
            if exact:
                try:
                    return self._operator_formula(name, data, operator, params, function)
                except (ValueError, TypeError, ArithmeticError) as exc:
                    applogger.warning(f"{name}: computed from the points - {exc}")
            return self._operator_on_grid(name, data, operator, other, function)
        if exact:
            try:
                return self._compute_symbolic_3d(name, data, model, function)
            except (ValueError, TypeError, ArithmeticError) as exc:
                applogger.warning(f"{name}: computed from the points - {exc}")
        return self._compute_one_3d(data, name, model)

    def _operator_formula(self, name: str, grid: Any, operator: str, params: Mapping[str, Any],
                          function: Any) -> CalculusResult:
        """*operator* of the series' f(x, y) as a formula: a stored function of its own, drawn live."""
        derived, query = self._derived(function, operator, params), function[2]
        x, y = grid[0].ravel(), grid[1].ravel()
        z = symbolic.evaluate2d(derived.text, function[1], query.parameters, x, y, functions=self._project_functions)
        return CalculusResult(
            source_name=name, result_name=f"{name} - {derived.label}", model=SURFACE_OPERATOR, x=x, y=y, z=z,
            metadata={"symbolic": derived.text, "written": derived.written, "operator": derived.label},
            function=self._stored_as(function, derived), query=query)

    def _operator_on_grid(self, name: str, grid: Any, operator: str, other: str, function: Any) -> CalculusResult:
        """*operator* of the points, by central differences."""
        x_grid, y_grid, z_grid, interpolated = grid
        v_grid = None
        if operator in surface_study.FIELD_OPERATORS:
            parameters, values = ([], {}) if function is None else (function[1], function[2].parameters)
            v_grid = symbolic.evaluate2d(other, parameters, values, x_grid, y_grid,
                                         functions=getattr(self, "_project_functions", None))
        label = surface_study.OPERATORS[operator]
        return CalculusResult(
            source_name=name, result_name=f"{name} - {label}", model=SURFACE_OPERATOR, x=x_grid.ravel(),
            y=y_grid.ravel(), z=surface_study.on_grid(operator, x_grid, y_grid, z_grid, v_grid).ravel(),
            metadata={"operator": label, "detail": "central differences over the x/y grid",
                      "interpolated": bool(interpolated)})

    @staticmethod
    def _formula(name: str, job: Callable[[], str]) -> str:
        """The formula *job* writes, or "": one that SymPy cannot write leaves the rest of the study."""
        try:
            return str(job())
        except Exception as exc:  # noqa: BLE001 - SymPy fails in many ways
            applogger.warning(f"{name}: no formula - {exc}")
            return ""

    def _surface_study(self, name: str, params: Mapping[str, Any], function: Any) -> dict[str, Any]:
        """f(x, y): its derivatives' formulas and its critical points. For a complex field, f(z): its poles."""
        stored, parameters, query = function
        assert query.y is not None
        expression, values, functions = str(stored["code_string"]), query.parameters, self._project_functions
        ranges = ((float(query.x.start), float(query.x.stop)), (float(query.y.start), float(query.y.stop)))
        found: dict[str, Any] = {"parameters": dict(values), "ranges": ranges, "formulas": [], "critical": ((), True)}
        field_of = complex_field.unwrap(expression)
        if field_of is not None:
            inner = field_of[0]
            found["formulas"] = [("f(z)", drawing.in_z(self._formula(
                name, lambda: symbolic.written(inner, parameters, functions=functions))))]
            for label, quantity, order in (("f′(z)", "derivative", 1), ("f″(z)", "derivative", 2),
                                           ("∫f(z) dz", "integral", 1)):
                found["formulas"].append((label, self._formula(name, lambda quantity=quantity, order=order: (
                    self._derived(function, quantity, params, order).written))))
            return {**found, "complex": complex_study.study(
                inner, parameters, values, *ranges[0], imaginary=ranges[1], functions=functions)}
        formulas = [("f(x, y)", symbolic.written(expression, parameters, functions=functions))]
        formulas += [(surface_study.OPERATORS[operator], self._formula(name, lambda operator=operator: (
            surface_study.formula(operator, expression, parameters, readable=True, functions=functions))))
            for operator in (surface_study.DX, surface_study.DY, surface_study.DXX, surface_study.DXY,
                             surface_study.DYY, surface_study.LAPLACIAN, surface_study.HESSIAN)]
        return {**found, "formulas": formulas, "critical": surface_study.critical_points(
            expression, parameters, values, *ranges, functions=functions)}

    def _curve_study(self, name: str, params: Mapping[str, Any], function: Any) -> dict[str, Any]:
        """Zeros, maxima, minima, inflections, asymptotes and limits of the series' formula on its x range, exact."""
        stored, parameters, query = function
        expression, functions = str(stored["code_string"]), self._project_functions
        start, stop = float(query.x.start), float(query.x.stop)
        study = symbolic.study(expression, parameters, query.parameters, start, stop, functions=functions)

        formulas = [("f(x)", self._formula(name, lambda: symbolic.written(expression, parameters, functions=functions))
                     or expression)]
        for order in range(1, int(params.get("study_order", 2)) + 1):
            formulas.append((f"f{'′' * order}(x)", self._formula(
                name, lambda order=order: symbolic.written(expression, parameters, order=order, functions=functions))))
        if params.get("axis_integral", True):
            formulas.append((f"∫f(x) dx, {start:.6g} → x" if params.get("from_start") else "∫f(x) dx",
                             self._formula(name, lambda: self._derived(function, "integral", params).written)))
        on_plane = complex_study.study(expression, parameters, query.parameters, start, stop, functions=functions) \
            if params.get("study_complex") else None
        return {"complex": on_plane, "formulas": formulas, "parameters": dict(query.parameters),
                "interval": (start, stop), "domain": study.domain, "points": sorted(study.points),
                "limits": dict(study.limits), "note": study.note, "symmetry": study.symmetry,
                "asymptotes": study.asymptotes, "asymptotes_complete": study.asymptotes_complete}

    # --- The report -----------------------------------------------------

    def format_results(self, results: Sequence[Any]) -> str:
        """A function study: its sections per series. The others: the results table, and each exact formula."""
        if self._draws_report_panels(results):
            return self.results_document(_("Function study"), *map(calculus_report.study_sections, results))
        report = super().format_results(results)
        exact = [(result.result_name,
                  calculus_report.readable(str(result.metadata.get("written") or result.metadata["symbolic"])))
                 for result in results if result.metadata.get("symbolic")]
        added = report_html.section(_("Exact formula"), report_html.summary_table(exact)) if exact else ""
        return report.replace("</body>", f"{added}</body>")

    def _compute_symbolic_3d(self, name: str, grid: tuple[np.ndarray, np.ndarray, np.ndarray, bool], model: str,
                             function: Any) -> CalculusResult:
        """The gradient or the double integral of the series' f(x, y), exact."""
        stored, parameters, query = function
        expression, values, functions = str(stored["code_string"]), query.parameters, self._project_functions
        if model == INTEGRAL_VOLUME_SURFACE:
            assert query.y is not None
            total, exact = symbolic.double_definite(
                expression, parameters, values, (float(query.x.start), float(query.x.stop)),
                (float(query.y.start), float(query.y.stop)), functions=functions)
            return CalculusResult(
                source_name=name, result_name=f"{name} - volume under surface", model=model,
                x=np.array([float(query.x.start), float(query.x.stop)]), y=np.array([total, total]), total=total,
                metadata={"symbolic": f"∬ {expression} dx dy over the rectangle = {exact}"})
        x, y = grid[0].ravel(), grid[1].ravel()
        text, *parts = (surface_study.formula(operator, expression, parameters, functions=functions)
                        for operator in (surface_study.GRADIENT, surface_study.DX, surface_study.DY))
        z, dz_dx, dz_dy = (symbolic.evaluate2d(part, parameters, values, x, y, functions=functions)
                           for part in (text, *parts))
        return CalculusResult(
            source_name=name, result_name=f"{name} - |grad z|", model=model, x=x, y=y, z=z, dz_dx=dz_dx, dz_dy=dz_dy,
            metadata={"symbolic": text}, function=self._stored_as(function, _Derived(text, text, "_grad", "|grad z|")),
            query=query)

    def _compute_one(
        self,
        name: str,
        x_values: np.ndarray,
        y_values: np.ndarray,
        model: str,
        params: Mapping[str, Any],
    ) -> CalculusResult:
        if CALCULUS_MODELS[model].kind == "derivative":
            return self._differentiate(name, x_values, y_values, model, params)
        return self._integrate(name, x_values, y_values, model, params)

    # --- Surfaces (a series with a z role): gradient and volume ---------

    def _compute_one_3d(
        self, grid: tuple[np.ndarray, np.ndarray, np.ndarray, bool], name: str, model: str
    ) -> CalculusResult:
        x_grid, y_grid, z_grid, interpolated = grid
        if model == DERIV_GRADIENT_SURFACE:
            return self._gradient_surface(name, x_grid, y_grid, z_grid, interpolated)
        return self._volume_surface(name, x_grid, y_grid, z_grid, interpolated)

    def _gradient_surface(
        self,
        name: str,
        x_grid: np.ndarray,
        y_grid: np.ndarray,
        z_grid: np.ndarray,
        interpolated: bool,
    ) -> CalculusResult:
        """Return the surface's gradient magnitude on the same grid (app.analysis.calculus)."""
        gradient = calc.surface_gradient(x_grid, y_grid, z_grid)
        return CalculusResult(
            source_name=name,
            result_name=f"{name} - |grad z|",
            model=DERIV_GRADIENT_SURFACE,
            x=x_grid.ravel(),
            y=y_grid.ravel(),
            z=gradient.magnitude.ravel(),
            dz_dx=gradient.dz_dx.ravel(),
            dz_dy=gradient.dz_dy.ravel(),
            metadata={
                "detail": "np.gradient over the x/y grid",
                "interpolated": bool(interpolated),
            },
        )

    def _volume_surface(
        self,
        name: str,
        x_grid: np.ndarray,
        y_grid: np.ndarray,
        z_grid: np.ndarray,
        interpolated: bool,
    ) -> CalculusResult:
        """Return the volume under the surface, by double Simpson integration."""
        volume = calc.surface_volume(x_grid, y_grid, z_grid)
        detail = "double Simpson's rule (x then y)"
        if volume.missing_cells:
            detail += (
                f"; {volume.missing_cells} of {z_grid.size} interpolated cell(s) outside "
                "the data's convex hull were treated as 0"
            )
        x_axis = x_grid[0, :]
        return CalculusResult(
            source_name=name,
            result_name=f"{name} - volume under surface",
            model=INTEGRAL_VOLUME_SURFACE,
            # A single number is still reported as a two-point flat line so it
            # can be stored and drawn like every other result.
            x=np.array([float(np.min(x_axis)), float(np.max(x_axis))]),
            y=np.array([volume.total, volume.total]),
            total=volume.total,
            metadata={"detail": detail, "interpolated": bool(interpolated)},
        )

    # --- Derivatives ---------------------------------------------------

    def _differentiate(
        self,
        name: str,
        x_values: np.ndarray,
        y_values: np.ndarray,
        model: str,
        params: Mapping[str, Any],
    ) -> CalculusResult:
        order = int(params.get("order", 1))
        unit_label, unit_seconds = self._temporal_unit(name, x_values)
        # x_calc is only for the derivative's own math - the result keeps the
        # original x_values (raw seconds for a dated series) so it still lands
        # on the axis's real date scale (restore_temporal_x).
        x_calc = x_values / unit_seconds if unit_label else x_values

        derivative = calc.differentiate(
            _DERIVATIVE_METHOD.get(model, calc.DERIVATIVE_SAVGOL),
            x_calc,
            y_values,
            order=order,
            window=int(params.get("window", 11)),
            polyorder=int(params.get("polyorder", 3)),
            smoothing=params.get("smoothing", 0),
        )
        for note in derivative.notes:
            applogger.warning(f"{name}: {note}")

        power = _power(order)
        base_name = f"{name} - d{power}y/dx{power}"
        result_name = f"{base_name} (x in {unit_label}s)" if unit_label else base_name
        return CalculusResult(
            source_name=name,
            result_name=result_name,
            model=model,
            x=x_values,
            y=derivative.values,
            metadata={"order": order, "detail": derivative.detail, "per": unit_label},
        )

    def _temporal_unit(self, name: str, x_values: np.ndarray) -> tuple[str, float]:
        """Return (unit name, seconds per unit) for *name*'s x, if temporal.

        ("", 1.0) for a plain numeric x - the empty label is also the signal
        callers use to skip rescaling entirely.
        """
        # getattr, not a direct read: tests run the numeric methods on a bare
        # cls.__new__(cls) instance, where _temporal_x_sources does not exist.
        if not getattr(self, "_temporal_x_sources", {}).get(name):
            return "", 1.0
        return calc.time_unit_of(x_values)

    # --- Integrals -----------------------------------------------------

    def _integrate(
        self,
        name: str,
        x_values: np.ndarray,
        y_values: np.ndarray,
        model: str,
        params: Mapping[str, Any],
    ) -> CalculusResult:
        corrected, baseline_detail = calc.subtract_baseline(
            x_values, y_values, str(params.get("baseline", BASELINE_NONE))
        )
        unit_label, unit_seconds = self._temporal_unit(name, x_values)
        x_calc = x_values / unit_seconds if unit_label else x_values
        unit_suffix = f" (x in {unit_label}s)" if unit_label else ""

        if model == INTEGRAL_CUMULATIVE:
            times = int(params.get("integral_order", 1))
            running = corrected
            for _ in range(max(1, times)):  # the integral of the integral...
                running = calc.cumulative_integral(x_calc, running)
            return CalculusResult(
                source_name=name,
                result_name=f"{name} - {_integral_sign(times)}{unit_suffix}",
                model=model,
                x=x_values,
                y=running,
                total=float(running[-1]) if running.size else 0.0,
                metadata={"baseline": baseline_detail, "per": unit_label, "integral_order": times},
            )

        area = calc.definite_integral(x_calc, corrected, simpson_rule=bool(params.get("simpson", False)))
        for note in area.notes:
            applogger.warning(f"{name}: {note}")
        return CalculusResult(
            source_name=name,
            result_name=f"{name} - area{unit_suffix}",
            model=model,
            # A single number still has to be a series to be stored and drawn,
            # so it is reported across the range it was computed over.
            x=np.array([float(x_values[0]), float(x_values[-1])]),
            y=np.array([area.total, area.total]),
            total=area.total,
            metadata={"baseline": baseline_detail, "rule": area.rule, "per": unit_label},
        )

    # ------------------------------------------------------------------
    # Where the results are drawn
    # ------------------------------------------------------------------

    def resolve_target_axis_id(
        self,
        selected_axis_id: int,
        results: Sequence[Any],
    ) -> int:
        """Return the axis to draw on: a new one unless asked otherwise.

        A derivative and its source almost never share a scale. Differentiating
        divides by dx, so a slow drift over thousands of seconds has a
        derivative near zero; drawn on the source's axis the result is a flat
        line on the zero gridline while the source fills the plot. An integral
        goes the other way and grows without bound. Either way both curves
        become unreadable, which is why this defaults to a new axis rather than
        following the usual "write back where the input came from" rule.

        A new axis on the same figure, not a new tab: the result is a second
        view of this chart's data and belongs beside it.
        """
        if self._draws_report_panels(results):
            return selected_axis_id  # the study makes its own axes
        if results and results[0].z is not None:
            # Contour Plot, not Surface: the magnitude is a scalar field
            # over (x, y), which is exactly what a contour map shows, and
            # (unlike Surface/Scatter3D) it needs no 3D projection.
            chart_type = "Contour Plot"
            options: dict[str, Any] = {"grid": True}
        else:
            chart_type = "Scatter Plot"
            options = {"grid": True, "linestyle": "-", "marker": ""}

        axis_id = self.resolve_destination_axis(
            selected_axis_id,
            chart_type=chart_type,
            title=self.current_model(),
            figure_name=self.result_figure_name(results, self.current_model()),
            options=options,
        )
        self._label_result_axis(results)
        return axis_id

    def _label_result_axis(self, results: Sequence[Any]) -> None:
        """Name the axis after what was actually computed.

        From the results rather than from the model name, because the same
        model produces different quantities: a first derivative and a second
        are both "Savitzky-Golay".
        """
        if self._result_axis_id is None or not results:
            return

        first = results[0]
        order = int(first.metadata.get("order", 1) or 1)
        spec = CALCULUS_MODELS.get(first.model)
        if "label" in first.metadata:
            y_label = str(first.metadata["label"])
        elif spec is not None and spec.kind == "derivative" and not spec.surface:
            y_label = f"d{_power(order)}y/dx{_power(order)}"
        elif first.model == DERIV_GRADIENT_SURFACE:
            y_label = "|\u2207z|"
        elif first.model == SURFACE_OPERATOR:
            y_label = str(first.metadata["operator"])
        elif first.model == INTEGRAL_VOLUME_SURFACE:
            y_label = "volume"
        else:
            y_label = _integral_sign(int(first.metadata.get("integral_order", 1) or 1))
        unit_label = str(first.metadata.get("per") or "")
        if unit_label:
            y_label = f"{y_label} (x in {unit_label}s)"

        # Exact: not the model's numerical method, which was not used; the formula is in the report.
        exact = _("Exact derivative (SymPy)") if spec is not None and spec.kind == "derivative" \
            else _("Exact integral (SymPy)")
        title = exact if first.function is not None else str(first.model or "")
        self.label_result_axis(title=title, y_label=y_label)

    # ------------------------------------------------------------------
    # Results
    # ------------------------------------------------------------------

    def _save_result_functions(self, results: Sequence[Any]) -> None:
        """The exact results as stored functions, named after theirs (Line_d1): their series draw them."""
        from app.data_operations import sympy_store

        for result in results:
            for function in self._functions_made(result):
                sympy_store.save(self._repo, function)
            source = getattr(self, "_series_functions", {}).get(result.source_name)
            if source is not None and result.model in ANALYTIC:
                sympy_store.keep_integrals(self._repo, source[0])

    @staticmethod
    def _functions_made(result: Any) -> list[dict[str, Any]]:
        """The stored functions *result* is drawn from: its own, or its study's axes'."""
        made = [getattr(result, "function", None), *(panel.function for panel in getattr(result, "panels", None) or ())]
        return [function for function in made if function is not None]

    @staticmethod
    def _draws_report_panels(results: Sequence[Any]) -> bool:
        return bool(results) and all(getattr(result, "panels", None) is not None for result in results)

    def recorded_table(self, axis_id: int, result: Any) -> str:
        return "" if getattr(result, "panels", None) is not None else super().recorded_table(axis_id, result)

    def draw_report_panels(self, results: Sequence[Any]) -> None:
        """The study's axes. On the same axis: what is marked on f, added to the curve already there."""
        panels = [panel for result in results for panel in result.panels or ()]
        if not panels:
            return
        self.current_figure_id = self._figure_id  # what create_report_figure adds the axes to
        descriptor = self._repo.load_figure_descriptor(self._figure_id)
        place, style = self.draw_on(), dict(self.generated_style_filter)
        if place == self.DEST_SAME_AXIS and any(axis.name == "Scatter Plot" for axis in descriptor.axes):
            own = [panel for panel in panels if panel.function is None and panel.query.y is None]
            marks = [mark for panel in own for mark in panel.report_panel(style, curve=False)[4]]
            drawn = [(*panels[0].report_panel(style)[:4], marks)] if own else [panels[0].report_panel(style)]
        else:
            drawn = [panel.report_panel(style) for panel in panels]
            if place != self.DEST_NEW_FIGURE and len(drawn) > 1 and int(descriptor.ncols or 1) == 1 \
                    and len(descriptor.axes) == 1:
                self._repo.set_figure_grid(self._figure_id, nrows=1, ncols=2)  # beside the chart, not one thin column
        names = ", ".join(result.source_name for result in results)
        self.create_report_figure(f"{_('Function study')} · {names}", self.format_results(results), drawn)

    def undo_tables(self, results: Sequence[Any]) -> list[str]:
        from app.data_operations import sympy_store

        return [sympy_store.TABLE] if any(map(self._functions_made, results)) else []

    def apply_results_to_axis(self, axis_id: int, results: Sequence[Any]) -> None:
        self._save_result_functions(results)
        super().apply_results_to_axis(axis_id, results)

    def preview_results_to_axis(self, axis_id: int, results: Sequence[Any]) -> None:
        self._save_result_functions(results)  # in the preview's savepoint: Cancel takes them away
        super().preview_results_to_axis(axis_id, results)

    def result_series_spec(
        self,
        axis_id: int,
        table_name: str,
        result: CalculusResult,
    ) -> ResultSeriesSpec:
        del axis_id
        function, query = result.function, result.query
        if function is not None and query is not None and query.y is not None:  # f(x, y): drawn on its z
            return ResultSeriesSpec(
                name=result.result_name,
                sql_query=function_sql(str(function["function_name"]), query.parameters, query.x, query.y),
                roles={"x": "x", "y": "y", "z": "z"},
                style=self.result_style(result),
            )
        if function is not None and query is not None:
            # A live function series: the derivative of the function, on the grid and values the series had.
            return ResultSeriesSpec(
                name=result.result_name,
                sql_query=function_sql(str(function["function_name"]), query.parameters, query.x),
                roles={"x": "x", "y": "y"},
                style=self.result_style(result, **self.RESULT_STYLE),
            )
        if result.z is not None:
            return ResultSeriesSpec(
                name=result.result_name,
                sql_query=f'SELECT x, y, z FROM "{table_name}"',
                roles={"x": "x", "y": "y", "z": "z"},
                style=self.result_style(result),
            )
        return self.curve_spec(table_name, result, **self.RESULT_STYLE)

    RESULT_TABLE_PREFIX = 'Calculus'
    RESULT_TABLE_VARIANT = 'model'

    RESULT_COLUMNS = (("Series", "left"), ("Model", "left"), ("Points", "right"), ("Total", "right"),
                      ("Detail", "left"))

    def result_row(self, result: CalculusResult) -> tuple[str, ...]:
        total = report_html.format_number(result.total) if result.total is not None else "&mdash;"
        return (result.source_name, result.model, report_html.format_number(result.y.size, digits=0), total,
                self.details(result.metadata, leave_out=("symbolic", "written")))

    def how_to_read(self, results: Sequence[Any]) -> list[str]:
        """An area, when one was computed."""
        if not results or results[0].total is None:
            return []
        return [line for line in [reading_guide.area(results[0].total,
                                                     per=str(results[0].metadata.get("per") or ""))] if line]

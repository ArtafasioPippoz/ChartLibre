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

import html
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from app import SVG
from app.analysis import calculus as calc
from app.analysis import complex_study, surface_study
from app.analysis import symbolic_calculus as symbolic
from app.data.repo.function_sql import FunctionQuery, function_sql, parse_function_sql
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
#: Not a derivative or an integral but what they are for: where a stored function has its zeros, maxima, minima,
#: inflections and limits - SymPy's, on the series' own x range. Only for a series drawn from a stored function.
STUDY = "Function study (SymPy)"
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
    INTEGRAL_VOLUME_SURFACE: CalculusModel(
        doc_title="Simpson's rule",
        doc_url="https://en.wikipedia.org/wiki/Simpson%27s_rule",
        kind="integral",
        surface=True,
    ),
    STUDY: CalculusModel(
        doc_title="Curve sketching",
        doc_url="https://en.wikipedia.org/wiki/Curve_sketching",
        kind="study",
    ),
}

#: The one-dimensional integrals: the models the baseline choice applies to.
INTEGRALS = tuple(
    name for name, model in CALCULUS_MODELS.items() if model.kind == "integral" and not model.surface
)


def _can_add_study(values: Mapping[str, Any]) -> bool:
    """Every model but the study itself can have the function's study added to its report."""
    return str(values.get("model") or DERIV_SAVGOL) != STUDY


def _studies(values: Mapping[str, Any]) -> bool:
    """A study of f(x) is made: as the model, or added to a derivative or an integral."""
    model = str(values.get("model") or DERIV_SAVGOL)
    return model == STUDY or (not CALCULUS_MODELS[model].surface and bool(values.get("full_study")))


def _readable(text: str) -> str:
    """A SymPy formula as one reads it: 1e-12 for 1.0e-12, x^2, a·x, n for the guard pos(n)."""
    text = re.sub(r"\d+\.\d+(?:e[+-]?\d+)?", lambda match: f"{float(match.group()):.6g}", text)
    text = re.sub(r"\b(?:pos|nz|safe|finite)\((\w+)\)", r"\1", text)
    text = re.sub(r"\boo\b", "∞", re.sub(r"\bpi\b", "π", text))
    return re.sub(r"\bAbs\(([^()]+)\)", r"|\1|", text).replace("**", "^").replace("*", "·")


def _readable_domain(text: str) -> str:
    """SymPy's Interval(...) and Union(...) as brackets."""
    brackets = {"": "[]", ".open": "()", ".Lopen": "(]", ".Ropen": "[)"}

    def interval(match: re.Match) -> str:
        left, right = brackets[match.group(1) or ""]
        return f"{left}{float(match.group(2)):.6g}, {float(match.group(3)):.6g}{right}"

    text = re.sub(r"Interval(\.open|\.Lopen|\.Ropen)?\(([^,()]+), ([^,()]+)\)", interval, text)
    if text.startswith("Union(") and text.endswith(")"):
        text = text[len("Union("):-1].replace("), [", ") ∪ [").replace("], (", "] ∪ (").replace("), (", ") ∪ (")
    return text


def _symmetry_lines(symmetry: symbolic.Symmetry) -> list[tuple[str, str]]:
    """Parity, period, axes and centres, as label and value."""
    parity = {"even": _("Even: f(-x) = f(x)"), "odd": _("Odd: f(-x) = -f(x)"), "both": _("Even and odd: f(x) = 0")}
    lines = [(_("Parity"), parity.get(symmetry.parity, _("Neither even nor odd")))]
    if symmetry.period is None:
        lines.append((_("Period"), _("No period found")))
    else:
        text, length = _readable(symmetry.period[0]), f"{symmetry.period[1]:.6g}"
        lines.append((_("Period"), text if text == length else f"{text} = {length}"))
        if symmetry.half_wave:
            lines.append((_("Half-wave"), "f(x + T/2) = -f(x)"))

    def listed(items: list[str]) -> str:
        return ", ".join(items[:8]) + (", ..." if len(items) > 8 else "") if items else _("None in this interval.")

    # + 0.0: no "-0".
    lines.append((_("Axes of symmetry"), listed([f"x = {round(c, 9) + 0.0:.6g}" for c in symmetry.axes])))
    lines.append((_("Centres of symmetry"), listed([f"({round(c, 9) + 0.0:.6g}; {round(d, 9) + 0.0:.6g})"
                                                    for c, d in symmetry.centres])))
    return lines


def _study_sections(result: CalculusResult) -> str:
    """One series' study: the formulas, then zeros, extrema, inflections and limits, a table each."""
    study = result.study or {}
    if "missing" in study:
        return report_html.section(result.source_name, report_html.note(study["missing"]))
    if "critical" in study:
        return _surface_study_sections(result.source_name, study)
    number = report_html.format_number

    def table(title: str, headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
        return report_html.section(title, report_html.table(
            headers, rows, align=("left",) + ("right",) * (len(headers) - 1),
            empty_message=_("None in this interval.")))

    start, stop = study["interval"]
    about = [(_("Interval"), f"[{start:.6g}, {stop:.6g}]"), (_("Domain"), _readable_domain(study["domain"]))]
    if study["parameters"]:
        about.append((_("Parameters"), ", ".join(f"{key} = {value:.6g}" for key, value in study["parameters"].items())))
    points = study["points"]
    kinds = {"maximum": _("Maximum"), "minimum": _("Minimum"), "stationary": _("Stationary"),
             "inflection": _("Inflection")}
    asymptote_kinds = {"vertical": _("Vertical"), "horizontal": _("Horizontal"), "oblique": _("Oblique")}
    formulas = report_html.table(
        ("", _("Formula")), [(html.escape(label), html.escape(_readable(text) if text else _("not found")))
                             for label, text in study["formulas"]], align=("left", "left"), wrap=True)
    return "".join((
        report_html.section(result.source_name, report_html.summary_table(about),
                            report_html.note(study["note"]) if study["note"] else ""),
        report_html.section(_("Formulas"), formulas),
        report_html.section(_("Symmetries"), report_html.summary_table(_symmetry_lines(study["symmetry"]))),
        table(_("Zeros"), ("x",), [(number(x),) for x, _y, kind in points if kind == "zero"]),
        table(_("Maxima and minima"), (_("Kind"), "x", "f(x)"),
              [(kinds[kind], number(x), number(y)) for x, y, kind in points
               if kind in ("maximum", "minimum", "stationary")]),
        table(_("Inflections"), ("x", "f(x)"), [(number(x), number(y)) for x, y, kind in points
                                                if kind == "inflection"]),
        report_html.section(_("Asymptotes"), report_html.table(
            (_("Kind"), _("Equation"), _("Where")),
            [(asymptote_kinds[kind], html.escape(_readable(equation)),
              html.escape(where.replace("->", "→").replace("oo", "∞")))
             for kind, equation, where in study["asymptotes"]],
            align=("left", "left", "left"), empty_message=_("None found.")),
            "" if study["asymptotes_complete"] else report_html.note(
                _("Not every limit could be computed: there may be others."))),
        table(_("Limits"), ("", _("Value")),
              [(html.escape(label.replace("->", "→").replace("oo", "∞")), html.escape(_readable(value)))
               for label, value in study["limits"].items()]),
        _complex_sections(study["complex"]) if study.get("complex") is not None else "",
    ))


def _complex_number(value: complex) -> str:
    """1 + 2i, with what is only rounding left out."""
    tiny = 1e-9 * max(1.0, abs(value))
    real, imaginary = (0.0 if abs(part) < tiny else part for part in (value.real, value.imag))
    size = "" if f"{abs(imaginary):.6g}" == "1" else f"{abs(imaginary):.6g}"
    if not imaginary:
        return f"{real:.6g}"
    if not real:
        return f"{'-' if imaginary < 0 else ''}{size}i"
    return f"{real:.6g} {'-' if imaginary < 0 else '+'} {size}i"


def _complex_sections(found: complex_study.ComplexStudy) -> str:
    """The function on the complex plane: its zeros, and its singularities with order and residue."""
    title = _("Complex plane")
    if found.refused:
        return report_html.section(title, report_html.note(
            _("Not studied - {reason}.").format(reason=found.refused)))
    kinds = {"pole": _("Pole"), "essential": _("Essential"), "removable": _("Removable"),
             "branch point": _("Branch point")}
    if found.region is None:
        where = _("The whole plane")
    else:
        left, right, low, high = found.region
        where = f"Re z: {left:.4g} … {right:.4g}, Im z: {low:.4g} … {high:.4g}"
    notes = "" if found.complete else report_html.note(
        _("The count could not be confirmed: there may be other zeros or singularities."))
    return "".join((
        report_html.section(title, report_html.summary_table([(_("Region"), where)]), notes),
        report_html.section(_("Singularities"), report_html.table(
            (_("Kind"), "z", _("Order"), _("Residue")),
            [(kinds[point.kind], _complex_number(point.at), str(point.order or ""),
              "" if point.residue is None else _complex_number(point.residue)) for point in found.singularities],
            align=("left", "right", "right", "right"), empty_message=_("None found."))),
        report_html.section(_("Complex zeros"), report_html.table(
            ("z", _("Multiplicity")), [(_complex_number(at), str(times)) for at, times in found.zeros],
            align=("right", "right"), empty_message=_("None found."))),
    ))


def _surface_study_sections(name: str, study: Mapping[str, Any]) -> str:
    """The study of f(x, y): its formulas and its critical points - and the complex function it draws, if any."""
    number = report_html.format_number
    kinds = {"maximum": _("Maximum"), "minimum": _("Minimum"), "saddle": _("Saddle"), "undecided": _("Undecided")}
    (x_low, x_high), (y_low, y_high) = study["ranges"]
    about = [(_("Interval"), f"x: [{x_low:.6g}, {x_high:.6g}], y: [{y_low:.6g}, {y_high:.6g}]")]
    if study["parameters"]:
        about.append((_("Parameters"), ", ".join(f"{key} = {value:.6g}" for key, value in study["parameters"].items())))
    if study.get("complex_formula"):
        about.append(("f(z)", _readable(re.sub(r"(?<![\w.])x(?!\w)", "z", study["complex_formula"]))))
    sections = [report_html.section(name, report_html.summary_table(about))]
    if study["formulas"]:
        sections.append(report_html.section(_("Formulas"), report_html.table(
            ("", _("Formula")), [(html.escape(label), html.escape(_readable(text) if text else _("not found")))
                                 for label, text in study["formulas"]], align=("left", "left"), wrap=True)))
    if study.get("complex") is not None:
        return "".join(sections) + _complex_sections(study["complex"])
    points, complete = study["critical"]
    sections.append(report_html.section(_("Critical points"), report_html.table(
        (_("Kind"), "x", "y", "f(x, y)"),
        [(kinds[point.kind], number(round(point.x, 9) + 0.0), number(round(point.y, 9) + 0.0), number(point.z))
         for point in points],
        align=("left", "right", "right", "right"), empty_message=_("None in this interval.")),
        "" if complete else report_html.note(
            _("The gradient is zero along a line, or at too many points: not all are listed."))))
    return "".join(sections)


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

    def to_df(self) -> pd.DataFrame:
        if self.z is not None:
            data: dict[str, np.ndarray] = {"x": self.x, "y": self.y, "z": self.z}
            if self.dz_dx is not None:
                data["dz_dx"] = self.dz_dx
            if self.dz_dy is not None:
                data["dz_dy"] = self.dz_dy
            return pd.DataFrame(data)
        return pd.DataFrame({"x": self.x, "y": self.y})


class SeriesCalculusDialog(DataOperationDialogBase):
    """Differentiate or integrate a chart series."""

    #: Where the result goes: the Charts tab's "Draw on".
    DESTINATIONS = (DataOperationDialogBase.DEST_SAME_AXIS, DataOperationDialogBase.DEST_NEW_AXIS, DataOperationDialogBase.DEST_NEW_FIGURE)
    DEFAULT_DESTINATION = DataOperationDialogBase.DEST_NEW_AXIS

    MODELS = CALCULUS_MODELS
    MODEL_TOOLTIP = "Choose the calculation."

    Name: str = "Calculus"
    Description = "Differentiate or integrate"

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
            visible_for={"model": (SURFACE_OPERATOR,)},
        ),
        TextParam(
            "field_v",
            "v(x, y)",
            tooltip="The field's second component, as a formula of x and y; the first is the series' function.",
            placeholder="x*y",
            visible_for={"model": (SURFACE_OPERATOR,), "operator": surface_study.FIELD_OPERATORS},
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
            visible_for={"model": (DERIV_SAVGOL, DERIV_GRADIENT, DERIV_SPLINE)},
        ),
        IntParam(
            "integral_order",
            "Integral order",
            tooltip="1 for the integral, 2 for the integral of the integral (the double integral of y(x)), and so on.",
            default_value=1,
            minimum=1,
            maximum=3,
            visible_for={"model": (INTEGRAL_CUMULATIVE,)},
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
                "A series drawn from a stored SymPy function is differentiated or integrated as a "
                "formula - d/dx (a*x**2) = 2*a*x; for f(x, y) the gradient and the double integral - rather "
                "than from its points; the result is a stored function too. Off: as any series."
            ),
            default_value=True,
            visible_if=lambda values: str(values.get("model") or DERIV_SAVGOL) != STUDY,
        ),
        BoolParam(
            "full_study",
            "Full function study",
            tooltip=(
                "For a series drawn from a stored function: the report adds the study of the function - for "
                "f(x, y) its derivatives and critical points; for f(x) domain, "
                "symmetries, zeros, maxima, minima, inflections, asymptotes, limits and the formulas."
            ),
            default_value=False,
            visible_if=lambda values: _can_add_study(values),
        ),
        BoolParam(
            "study_complex",
            "Complex plane: poles and residues",
            tooltip="The function with x complex: its zeros, poles with their order and residue, essential "
                    "singularities and branch points.",
            default_value=False,
            visible_if=lambda values: _studies(values),
        ),
        IntParam(
            "study_order",
            "Derivatives listed",
            tooltip="The report writes the formulas of f'(x), f''(x)... up to this order.",
            default_value=2,
            minimum=1,
            maximum=4,
            visible_if=lambda values: _studies(values),
        ),
        BoolParam(
            "study_integral",
            "Antiderivative",
            tooltip="Write the formula of the integral of f from the start of the interval, when there is one.",
            default_value=True,
            visible_if=lambda values: _studies(values),
        ),
        BoolParam(
            "study_range",
            "Choose the interval",
            tooltip="Off: the study runs over the series' own x range.",
            default_value=False,
            visible_if=lambda values: _studies(values),
        ),
        FloatParam(
            "study_from",
            "From x",
            default_value=-10.0,
            decimals=4,
            visible_if=lambda values: _studies(values) and bool(values.get("study_range")),
        ),
        FloatParam(
            "study_to",
            "To x",
            default_value=10.0,
            decimals=4,
            visible_if=lambda values: _studies(values) and bool(values.get("study_range")),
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

    def read_series(self, row: Any, name: str) -> Any:
        self._stored_function_of(row, name)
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
        query = parse_function_sql(str(row["sql_query"] or ""))
        surface = CALCULUS_MODELS[self.current_model()].surface
        stored = sympy_store.get(self._repo, query.name) if query is not None and (query.y is not None) == surface \
            else None
        if stored is None or str(stored.get("source_type", "")).lower() != "expression":
            return
        info = sympy_store.payload(stored)
        if int(info["ndim"]) == (2 if surface else 1) and sympy_store.is_trusted(info):
            functions[name] = (stored, list(info["params"]), query)

    def compute_series(
        self, name: str, data: Any, settings: tuple[str, dict[str, Any]]
    ) -> CalculusResult:
        model, params = settings
        function = getattr(self, "_series_functions", {}).get(name)
        if CALCULUS_MODELS[model].surface:
            result = self._compute_surface(name, data, model, params, function)
            if params.get("full_study"):
                result.study = self._study_or_why_not(name, function, lambda: self._surface_study(name, *function))
            return result
        x_values, y_values = data
        if model == STUDY:
            if function is None:
                raise ValueError(_("A function study needs a series drawn from a stored function (a formula)."))
            return self._compute_study(name, x_values, params, *function)
        result = self._compute_curve(name, x_values, y_values, model, params, function)
        if params.get("full_study"):
            result.study = self._study_or_why_not(
                name, function, lambda: self._compute_study(name, x_values, params, *function).study)
        return result

    @staticmethod
    def _study_or_why_not(name: str, function: Any, job: Any) -> dict[str, Any]:
        """The study *job* makes - or, in its place, why there is none: the derivative or the integral is still good."""
        if function is None:
            return {"missing": _("No function study: the series is not drawn from a stored function (a formula).")}
        try:
            return job()
        except Exception as exc:  # noqa: BLE001 - as above
            applogger.warning(f"{name}: no function study - {exc}")
            return {"missing": _("No function study: {reason}").format(reason=exc)}

    def _compute_surface(self, name: str, data: Any, model: str, params: Mapping[str, Any],
                         function: Any) -> CalculusResult:
        """A surface's operator or volume: the formula's when there is one, else the grid's."""
        exact = function is not None and params.get("symbolic", True)
        if model == SURFACE_OPERATOR:
            operator, other = str(params.get("operator") or surface_study.LAPLACIAN), str(params.get("field_v") or "")
            if operator in surface_study.FIELD_OPERATORS and not other.strip():
                raise ValueError(_("The divergence and the curl need the field's second component, v(x, y)."))
            if exact:
                try:
                    return self._operator_formula(name, data, operator, other, *function)
                except (ValueError, TypeError, ArithmeticError) as exc:
                    applogger.warning(f"{name}: computed from the points - {exc}")
            return self._operator_on_grid(name, data, operator, other, function)
        if exact:
            try:
                return self._compute_symbolic_3d(name, data, model, *function)
            except (ValueError, TypeError, ArithmeticError) as exc:
                applogger.warning(f"{name}: computed from the points - {exc}")
        return self._compute_one_3d(data, name, model)

    def _operator_formula(self, name: str, grid: Any, operator: str, other: str, stored: Mapping[str, Any],
                          parameters: list[str], query: FunctionQuery) -> CalculusResult:
        """*operator* of the series' f(x, y) as a formula: a stored function of its own, drawn live."""
        expression, functions = str(stored["code_string"]), self._project_functions
        result_expression = surface_study.formula(operator, expression, parameters, other=other, functions=functions)
        written = surface_study.formula(operator, expression, parameters, other=other, readable=True,
                                        functions=functions)
        x, y = grid[0].ravel(), grid[1].ravel()
        z = symbolic.evaluate2d(result_expression, parameters, query.parameters, x, y, functions=functions)
        label = surface_study.OPERATORS[operator]
        stem = getattr(self, "_result_stem", "")
        function = {**dict(stored), "function_name": f"{stem or stored['function_name']}_{operator}",
                    "code_string": result_expression, "description": f"{label} of {stored['function_name']}"}
        return CalculusResult(source_name=name, result_name=f"{name} - {label}", model=SURFACE_OPERATOR, x=x, y=y, z=z,
                              metadata={"symbolic": result_expression, "written": written, "operator": label},
                              function=function, query=query)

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

    def _surface_study(self, name: str, stored: Mapping[str, Any], parameters: list[str],
                       query: FunctionQuery) -> dict[str, Any]:
        """f(x, y): its derivatives' formulas and its critical points. For a complex field, f(z): its poles."""
        assert query.y is not None
        expression, values, functions = str(stored["code_string"]), query.parameters, self._project_functions
        ranges = ((float(query.x.start), float(query.x.stop)), (float(query.y.start), float(query.y.stop)))
        found: dict[str, Any] = {"parameters": dict(values), "ranges": ranges, "formulas": [], "critical": ((), True)}
        field_of = complex_field.unwrap(expression)
        if field_of is not None:
            formula = symbolic.written(field_of[0], parameters, functions=functions)
            return {**found, "complex_formula": formula, "complex": complex_study.study(
                field_of[0], parameters, values, *ranges[0], imaginary=ranges[1], functions=functions)}
        formulas = [("f(x, y)", symbolic.written(expression, parameters, functions=functions))]
        for operator in (surface_study.DX, surface_study.DY, surface_study.DXX, surface_study.DXY, surface_study.DYY,
                         surface_study.LAPLACIAN, surface_study.HESSIAN):
            try:
                text = surface_study.formula(operator, expression, parameters, readable=True, functions=functions)
            except Exception as exc:  # noqa: BLE001 - one formula SymPy cannot write leaves the rest
                applogger.warning(f"{name}: no formula - {exc}")
                text = ""
            formulas.append((surface_study.OPERATORS[operator], text))
        return {**found, "formulas": formulas, "critical": surface_study.critical_points(
            expression, parameters, values, *ranges, functions=functions)}

    def _compute_curve(self, name: str, x_values: np.ndarray, y_values: np.ndarray, model: str,
                       params: Mapping[str, Any], function: Any) -> CalculusResult:
        """The derivative or the integral: the formula's when there is one, else the points'."""
        if function is not None and params.get("symbolic", True):
            try:
                return self._compute_symbolic(name, x_values, model, params, *function)
            except (ValueError, TypeError, ArithmeticError) as exc:
                # No closed form, or a baseline only the points can take: as any series.
                applogger.warning(f"{name}: computed from the points - {exc}")
        return self._compute_one(name, x_values, y_values, model, params)

    def _compute_symbolic(self, name: str, x_values: np.ndarray, model: str, params: Mapping[str, Any],
                          stored: Mapping[str, Any], parameters: list[str], query: FunctionQuery) -> CalculusResult:
        """The derivative or integral of the series' formula; the curves a stored function of their own."""
        expression, values = str(stored["code_string"]), query.parameters
        if CALCULUS_MODELS[model].kind == "derivative":
            order = int(params.get("order", 1))
            result_expression = symbolic.derivative(expression, parameters, order, functions=self._project_functions)
            as_written: dict[str, Any] = {"order": order}
            power = _power(order)
            suffix, result_name = f"_d{order}", f"{name} - d{power}y/dx{power}"
        else:
            if str(params.get("baseline", BASELINE_NONE)) != BASELINE_NONE:
                raise ValueError("a baseline is taken from the points")
            if model == INTEGRAL_DEFINITE:
                total, exact = symbolic.definite(expression, parameters, values, float(x_values[0]),
                                                 float(x_values[-1]), functions=self._project_functions)
                return CalculusResult(
                    source_name=name, result_name=f"{name} - area", model=model,
                    x=np.array([float(x_values[0]), float(x_values[-1])]), y=np.array([total, total]), total=total,
                    metadata={"symbolic": f"∫ {expression} dx from a_ to b_ = {exact}"})
            times = int(params.get("integral_order", 1)) if model == INTEGRAL_CUMULATIVE else 1
            result_expression = symbolic.antiderivative(expression, parameters, float(query.x.start), order=times,
                                                        functions=self._project_functions)
            as_written = {"integral_from": float(query.x.start), "times": times}
            suffix, result_name = ("_int" if times == 1 else f"_int{times}"), f"{name} - {_integral_sign(times)}"
        y = symbolic.evaluate(result_expression, parameters, values, x_values, functions=self._project_functions)
        try:
            written = symbolic.written(expression, parameters, functions=self._project_functions, **as_written)
        except Exception:  # noqa: BLE001 - only how it reads: the formula computed with says the same
            written = result_expression
        # Named as the Charts tab's Result name says, when one is typed; else after the function (Curve_d1).
        stem = getattr(self, "_result_stem", "")
        function = {**dict(stored), "function_name": f"{stem or stored['function_name']}{suffix}",
                    "code_string": result_expression,
                    "description": f"{result_name.split(' - ', 1)[-1]} of {stored['function_name']}"}
        return CalculusResult(
            source_name=name, result_name=result_name, model=model, x=x_values, y=y,
            total=float(y[-1]) if CALCULUS_MODELS[model].kind == "integral" and y.size else None,
            metadata={"symbolic": result_expression, "written": written}, function=function, query=query)

    def _compute_study(self, name: str, x_values: np.ndarray, params: Mapping[str, Any], stored: Mapping[str, Any],
                       parameters: list[str], query: FunctionQuery) -> CalculusResult:
        """Zeros, maxima, minima, inflections and limits of the series' formula on its x range, exact."""
        expression, functions = str(stored["code_string"]), self._project_functions
        start, stop = float(x_values[0]), float(x_values[-1])
        if params.get("study_range"):
            start, stop = float(params["study_from"]), float(params["study_to"])
            if not start < stop:
                raise ValueError(_("The interval must start before it ends."))
        study = symbolic.study(expression, parameters, query.parameters, start, stop, functions=functions)

        def formula(job: Any) -> str:
            try:
                return str(job())
            except Exception as exc:  # noqa: BLE001 - one formula SymPy cannot write leaves the rest of the study
                applogger.warning(f"{name}: no formula - {exc}")
                return ""

        formulas = [("f(x)", formula(lambda: symbolic.written(expression, parameters, functions=functions))
                     or expression)]
        for order in range(1, int(params.get("study_order", 2)) + 1):
            formulas.append((f"f{'′' * order}(x)", formula(
                lambda order=order: symbolic.written(expression, parameters, order=order, functions=functions))))
        if params.get("study_integral", True):
            formulas.append((f"∫f(x) dx, {start:.6g} → x", formula(
                lambda: symbolic.written(expression, parameters, integral_from=start, functions=functions))))
        points = sorted(study.points)
        on_plane = complex_study.study(expression, parameters, query.parameters, start, stop, functions=functions) \
            if params.get("study_complex") else None
        found = {"complex": on_plane, "formulas": formulas, "parameters": dict(query.parameters), "interval": (start, stop),
                 "domain": study.domain, "points": points, "limits": dict(study.limits), "note": study.note,
                 "symmetry": study.symmetry, "asymptotes": study.asymptotes, "asymptotes_complete": study.asymptotes_complete}
        return CalculusResult(
            source_name=name, result_name=f"{name} - study", model=STUDY, study=found,
            x=np.array([point[0] for point in points], dtype=float),
            y=np.array([point[1] for point in points], dtype=float))

    # --- The report -----------------------------------------------------

    def format_results(self, results: Sequence[Any]) -> str:
        """The study model: its sections per series. The others: the results table, each exact formula, and the
        function study when it was asked for."""
        if results and results[0].model == STUDY:
            return self.results_document(self.current_model(), *(_study_sections(result) for result in results))
        report = super().format_results(results)
        exact = [(result.result_name, _readable(str(result.metadata.get("written") or result.metadata["symbolic"])))
                 for result in results if result.metadata.get("symbolic")]
        added = report_html.section(_("Exact formula"), report_html.summary_table(exact)) if exact else ""
        added += "".join(_study_sections(result) for result in results if result.study is not None)
        return report.replace("</body>", f"{added}</body>")

    def _compute_symbolic_3d(self, name: str, grid: tuple[np.ndarray, np.ndarray, np.ndarray, bool], model: str,
                             stored: Mapping[str, Any], parameters: list[str], query: FunctionQuery,
                             ) -> CalculusResult:
        """The gradient or the double integral of the series' f(x, y), exact."""
        expression, values, functions = str(stored["code_string"]), query.parameters, self._project_functions
        x_grid, y_grid = grid[0], grid[1]
        if model == INTEGRAL_VOLUME_SURFACE:
            assert query.y is not None
            total, exact = symbolic.double_definite(
                expression, parameters, values, (float(query.x.start), float(query.x.stop)),
                (float(query.y.start), float(query.y.stop)), functions=functions)
            return CalculusResult(
                source_name=name, result_name=f"{name} - volume under surface", model=model,
                x=np.array([float(query.x.start), float(query.x.stop)]), y=np.array([total, total]), total=total,
                metadata={"symbolic": f"∬ {expression} dx dy over the rectangle = {exact}"})
        result_expression = symbolic.gradient_magnitude(expression, parameters, functions=functions)
        dz_dx_text, dz_dy_text = symbolic.partials(expression, parameters, functions=functions)
        x_flat, y_flat = x_grid.ravel(), y_grid.ravel()

        def at_points(text: str) -> np.ndarray:
            return symbolic.evaluate2d(text, parameters, values, x_flat, y_flat, functions=functions)

        stem = getattr(self, "_result_stem", "")
        function = {**dict(stored), "function_name": f"{stem or stored['function_name']}_grad",
                    "code_string": result_expression, "description": f"|grad z| of {stored['function_name']}"}
        return CalculusResult(
            source_name=name, result_name=f"{name} - |grad z|", model=model, x=x_flat, y=y_flat,
            z=at_points(result_expression), dz_dx=at_points(dz_dx_text), dz_dy=at_points(dz_dy_text),
            metadata={"symbolic": result_expression}, function=function, query=query)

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
        is_surface_gradient = bool(results and results[0].model in (DERIV_GRADIENT_SURFACE, SURFACE_OPERATOR))
        if is_surface_gradient:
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
        if first.model == STUDY:
            self.label_result_axis(title=_("Function study (SymPy)"), y_label="f(x)")
            return
        if spec is not None and spec.kind == "derivative" and not spec.surface:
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
            if getattr(result, "function", None) is not None:
                sympy_store.save(self._repo, result.function)

    def undo_tables(self, results: Sequence[Any]) -> list[str]:
        from app.data_operations import sympy_store

        return [sympy_store.TABLE] if any(getattr(result, "function", None) for result in results) else []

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
        if result.model == STUDY:  # the special points, marked
            return self.curve_spec(table_name, result, linestyle="", marker="o", markersize=7)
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

"""The axes of Calculus' function study: f with its maxima, minima, inflections and asymptotes marked, its
derivatives and its antiderivative - or, for f(x, y), the gradient, the Laplacian, the curl... - one panel each.

Nothing here reads a widget or the project: a panel is made on the worker, and the dialog stores its function and
draws it (create_report_figure).
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.analysis import symbolic_calculus as symbolic
from app.data.repo.function_sql import LOG, FunctionQuery, GridRange, function_sql
from app.plugin_api.charts.axis_options import LIMITS_AUTO_X
from app.plugin_api.data_operations.quick_answer import points_query
from app.utils.i18n import _

_XY = {"x": "x", "y": "y"}
_XYZ = {"x": "x", "y": "y", "z": "z"}
#: How each kind of point is drawn on f(x): marker and colour.
_MARKS = {"maximum": ("^", "#c62828"), "minimum": ("v", "#1565c0"), "inflection": ("D", "#6a1b9a"),
          "stationary": ("s", "#ef6c00"), "zero": ("o", "#2e7d32")}
#: ... and on a map of f(x, y) or f(z), written as text: a contour axis draws one series only.
_SIGNS = {"maximum": "▲", "minimum": "▼", "saddle": "✕", "undecided": "?", "pole": "✕", "essential": "✱",
          "branch point": "◆", "removable": "◌", "zero": "○"}
#: Above this many, a map's points are signs without their names.
_NAMED_POINTS = 12
_ASYMPTOTE = {"linestyle": "--", "marker": "", "linewidth": 1.1, "color": "#757575"}


@dataclass(slots=True)
class Panel:
    """One axis of the study: a function over the series' range, and what is marked on it."""

    title: str
    y_label: str
    #: The series' name, and the function it draws.
    name: str
    function_name: str
    query: FunctionQuery
    #: The function to store for it; None for the study's own f, which is stored already.
    function: dict[str, Any] | None = None
    #: More series: (name, sql, roles, style).
    marks: list[tuple[str, str, dict[str, str], dict[str, Any]]] = field(default_factory=list)
    options: dict[str, Any] = field(default_factory=dict)
    x_label: str = "x"
    #: The contour levels of a map, when its values run to infinity; "" for the chart's own.
    levels: str = ""

    def report_panel(self, style: Mapping[str, Any], *, curve: bool = True) -> tuple[Any, ...]:
        """As create_report_figure takes it; *curve* False: only the marks, for an axis that shows f already."""
        surface = self.query.y is not None
        sql = function_sql(self.function_name, self.query.parameters, self.query.x, self.query.y)
        line: dict[str, Any] = {"linestyle": "-", "marker": ""}
        if surface:
            line = {"levels": self.levels, "extend": "both"} if self.levels else {}
        series = [(self.name, sql, dict(_XYZ if surface else _XY), {**style, **line})] if curve else []
        series += [(name, query, roles, {**style, **own}) for name, query, roles, own in self.marks]
        if self.function is not None and not surface:
            # A derivative's axis is named by its title: a legend would only cover the curve.
            series = [(name, query, roles, {**own, "show_in_legend": False}) for name, query, roles, own in series]
        return ("Contour Plot" if surface else "Scatter Plot", self.title, self.x_label, self.y_label, series,
                {"grid": True, **self.options})


def grid_values(grid: GridRange) -> np.ndarray:
    """The x the function series is drawn at."""
    if grid.spacing == LOG:
        return np.geomspace(float(grid.start), float(grid.stop), max(2, int(grid.points)))
    return np.linspace(float(grid.start), float(grid.stop), max(2, int(grid.points)))


def kind_names() -> dict[str, str]:
    return {"maximum": _("Maxima"), "minimum": _("Minima"), "inflection": _("Inflections"),
            "stationary": _("Stationary"), "zero": _("Zeros")}


def point_marks(points: Sequence[tuple[float, float, str]]) -> list[tuple]:
    """The study's points on f(x), a series for each kind."""
    names, marks = kind_names(), []
    for kind, (marker, colour) in _MARKS.items():
        found = [(float(x), float(y)) for x, y, of in points if of == kind and np.isfinite(y)]
        if found:
            marks.append((names[kind], points_query(found), dict(_XY),
                          {"linestyle": "", "marker": marker, "markersize": 8.0, "color": colour}))
    return marks


def asymptote_marks(asymptotes: Sequence[tuple[str, str, str]], interval: tuple[float, float],
                    view: tuple[float, float]) -> list[tuple]:
    """The asymptotes as dashed lines named by their equation; a vertical one as tall as *view*."""
    marks = []
    # One line for the asymptote of both ends.
    for kind, equation in dict.fromkeys((kind, equation) for kind, equation, _where in asymptotes):
        text = equation.split("=", 1)[1].strip()
        if kind == "vertical":
            at = float(text)
            ends = [(at, view[0]), (at, view[1])]
        else:
            values = symbolic.evaluate(text, [], {}, np.array(interval, dtype=float))
            ends = [(float(x), float(y)) for x, y in zip(interval, values, strict=True)]
        marks.append((equation, points_query(ends), dict(_XY), dict(_ASYMPTOTE)))
    return marks


def view_of(y: np.ndarray, *, also: Sequence[float] = ()) -> tuple[float, float]:
    """The heights worth showing of a curve that runs to infinity: those of most of it, and *also* these."""
    finite = y[np.isfinite(y)]
    if not finite.size:
        return -1.0, 1.0
    low, high = (float(value) for value in np.percentile(finite, (8, 92)))
    low, high = min([low, *also]), max([high, *also])
    room = 0.35 * (high - low) or max(1.0, abs(high))
    return low - room, high + room


def levels(z: np.ndarray) -> str:
    """Contour levels for a map with poles, over most of its values: evenly cut up to the highest, it would be one
    colour with a dot. "" when it has none."""
    finite = z[np.isfinite(z)]
    if finite.size < 10:
        return ""
    low, high = (float(value) for value in np.percentile(finite, (3, 92)))
    if not high > low or float(finite.max() - finite.min()) < 6.0 * (high - low):
        return ""
    return ", ".join(f"{value:.4g}" for value in np.linspace(low, high, 13))


def limits(view: tuple[float, float]) -> dict[str, Any]:
    return {"limits_mode": LIMITS_AUTO_X, "y_min": view[0], "y_max": view[1]}


def map_notes(points: Sequence[tuple[float, float, str, str]]) -> list[dict[str, Any]]:
    """The (x, y, kind, name) of a map as annotations: a sign on the place, and its name when they are few."""
    named = len(points) <= _NAMED_POINTS
    return [{"x": float(x), "y": float(y), "type": "boxed text",
             "text": f"{_SIGNS[kind]} {name}" if named else _SIGNS[kind],
             "kwargs": {"ha": "center", "va": "center", "fontsize": 8}} for x, y, kind, name in points]


def in_z(text: str) -> str:
    """A formula of x written in z: what it is when x is complex."""
    return re.sub(r"(?<![\w.])x(?!\w)", "z", text)

"""A line pattern of one's own set as a chart option is drawn: "..--", "(0, (5, 2))"."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from app.charts.bar import BarAxisRenderer, HorizontalBarAxisRenderer
from app.charts.pareto import ParetoAxisRenderer
from app.charts.scatter import ScatterAxisRenderer
from app.charts.surface import Line3DAxisRenderer
from app.charts.time_series import TimeSeriesAxisRenderer
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.dashes import to_matplotlib

OWN = ["..--", "(0, (5, 2, 1, 2))", "--", "dotted"]
LINE = {"x": np.arange(30.0), "y": np.arange(30.0)}
BARS = {"X": np.array(list("abc")), "Y": np.array([3.0, 2, 1])}
CASES = [
    (TimeSeriesAxisRenderer, "linestyle", LINE),
    (TimeSeriesAxisRenderer, "rolling_linestyle", LINE),
    (ScatterAxisRenderer, "linestyle", LINE),
    (BarAxisRenderer, "linestyle", BARS),
    (HorizontalBarAxisRenderer, "linestyle", BARS),
    (ParetoAxisRenderer, "linestyle", BARS),
    (Line3DAxisRenderer, "linestyle", {**LINE, "z": np.arange(30.0)}),
]


def _render(renderer, columns, options, style):
    figure = Figure()
    axes = figure.add_subplot(projection="3d" if renderer is Line3DAxisRenderer else None)
    axes._chartlibre_axis_id = 1
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style=style)], options)
    figure.savefig(io.BytesIO(), format="svg")
    return figure


def _patterns(figure: Figure) -> list:
    """The dash pattern of every line and bar drawn, in line widths."""
    artists = [artist for axes in figure.axes for artist in (*axes.lines, *axes.patches)]
    return [artist._unscaled_dash_pattern[1] for artist in artists]


def _wanted(text: str):
    from matplotlib.lines import Line2D

    return Line2D([], [], linestyle=to_matplotlib(text))._unscaled_dash_pattern[1]


@pytest.mark.parametrize("text", OWN)
@pytest.mark.parametrize(("renderer", "key", "columns"), CASES)
def test_the_option_pattern_is_drawn(renderer, key, columns, text) -> None:
    figure = _render(renderer, columns, {key: text, "rolling_window": 3}, {"linestyle": "default"})
    wanted = _wanted(text)
    assert any(found is not None and np.allclose(found, wanted) and len(found) == len(wanted)
               for found in _patterns(figure)), _patterns(figure)


@pytest.mark.parametrize(("renderer", "key", "columns"), CASES)
@pytest.mark.parametrize("wrong", ["not a line", "(1, 2", "none", "default"])
def test_what_cannot_be_drawn_costs_the_pattern_not_the_chart(renderer, key, columns, wrong) -> None:
    _render(renderer, columns, {key: wrong, "rolling_window": 3}, {"linestyle": "default"})


@pytest.mark.parametrize("text", ["..--", "not a line"])
def test_a_series_rolling_pattern(text) -> None:
    figure = _render(TimeSeriesAxisRenderer, LINE, {"rolling_window": 3},
                     {"linestyle": "default", "rolling_linestyle": text})
    wanted = _wanted("..--" if text == "..--" else "--")  # what cannot be drawn leaves the dashed rolling line
    assert any(found is not None and len(found) == len(wanted) and np.allclose(found, wanted)
               for found in _patterns(figure))

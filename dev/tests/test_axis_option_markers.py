"""A marker of one's own set as a chart's option (not on the series) is drawn: character, shape, path."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure
from matplotlib.markers import MarkerStyle

from app.charts.box import BoxAxisRenderer
from app.charts.contour import ContourAxisRenderer
from app.charts.interaction import InteractionAxisRenderer
from app.charts.scatter import ScatterAxisRenderer
from app.charts.strip import StripAxisRenderer
from app.charts.surface import Line3DAxisRenderer, Scatter3DAxisRenderer
from app.charts.time_series import TimeSeriesAxisRenderer
from app.plugin_api.charts import kwarg_spec
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.markers import to_matplotlib

OWN = ["★", "(5, 1, 0)", "(5, 1, 0, 0.3)", "M0,0 L10,0 L5,8 Z", "6", "o"]
SPEC = {"marker": {"default": "o", "type": str, "kind": "marker"}}
LINE = {"x": np.arange(6.0), "y": np.arange(6.0)}
CASES = [
    (TimeSeriesAxisRenderer, "marker", LINE),
    (ScatterAxisRenderer, "marker", LINE),
    (InteractionAxisRenderer, "marker", {"x": np.array(["a", "b"] * 3), "y": np.arange(6.0)}),
    (StripAxisRenderer, "marker", {"y": np.arange(6.0)}),
    (BoxAxisRenderer, "sym", {"group": np.array(["a"] * 7), "value": np.array([1.0, 2, 2, 3, 3, 4, 40])}),
    (ContourAxisRenderer, "point_marker", {"x": np.tile(np.arange(4.0), 4), "y": np.repeat(np.arange(4.0), 4),
                                           "z": np.arange(16.0)}),
    (Scatter3DAxisRenderer, "marker", {**LINE, "z": np.arange(6.0)}),
    (Line3DAxisRenderer, "marker", {**LINE, "z": np.arange(6.0)}),
]


def _axes(figure: Figure, renderer):
    return figure.add_subplot(projection="3d" if renderer in (Scatter3DAxisRenderer, Line3DAxisRenderer) else None)


def _same(drawn, text: str) -> bool:
    wanted, found = MarkerStyle(to_matplotlib(text)), MarkerStyle(drawn)
    a = wanted.get_path().transformed(wanted.get_transform()).vertices
    b = found.get_path().transformed(found.get_transform()).vertices
    return a.shape == b.shape and np.allclose(a, b)


def _markers(axes) -> list:
    """Every marker drawn, as matplotlib's MarkerStyle takes it: the lines' and the point collections' paths."""
    found = [line.get_marker() for line in axes.lines]
    return found + [path for collection in axes.collections for path in collection.get_paths()]


def _drawn(axes, text: str) -> bool:
    wanted = MarkerStyle(to_matplotlib(text))
    path = wanted.get_path().transformed(wanted.get_transform()).vertices
    for item in _markers(axes):
        vertices = getattr(item, "vertices", None)
        if vertices is not None and vertices.shape == path.shape and np.allclose(vertices, path):
            return True  # a collection's path is the marker already transformed
        if not (isinstance(item, str) and item.lower() in ("", "none")) and _same(item, text):
            return True
    return False


@pytest.mark.parametrize("text", OWN)
@pytest.mark.parametrize(("renderer", "key", "columns"), CASES)
def test_the_option_marker_is_drawn(renderer, key, columns, text) -> None:
    figure = Figure()
    axes = _axes(figure, renderer)
    axes._chartlibre_axis_id = 1
    options = {key: text, "show_points": True}
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style={"marker": "default"})],
                           options)
    figure.savefig(io.BytesIO(), format="svg")
    assert _drawn(axes, text)


@pytest.mark.parametrize(("renderer", "key", "columns"), CASES)
@pytest.mark.parametrize("wrong", ["image:none-such", "not a marker", "none"])
def test_what_cannot_be_drawn_costs_the_marker_not_the_chart(renderer, key, columns, wrong) -> None:
    figure = Figure()
    axes = _axes(figure, renderer)
    axes._chartlibre_axis_id = 1
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style={"marker": "default"})],
                           {key: wrong, "show_points": True})
    figure.savefig(io.BytesIO(), format="png")


def test_resolving_a_marker() -> None:
    assert kwarg_spec.resolve(SPEC, [{"marker": "6"}]) == {"marker": 6}
    assert kwarg_spec.resolve(SPEC, [{"marker": "none"}]) == {"marker": "none"}
    assert kwarg_spec.resolve(SPEC, [{"marker": "(5, 0, 0)"}]) == {"marker": (5, 0, 0)}
    dropped: list = []
    assert kwarg_spec.resolve(SPEC, [{"marker": "not a marker"}], dropped) == {} and dropped
    assert kwarg_spec.resolve(SPEC, [{"marker": "default"}]) == {}

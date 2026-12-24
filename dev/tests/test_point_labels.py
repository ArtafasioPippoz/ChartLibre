"""The "label" role: the text of a column written at each mark (app/plugin_api/charts/point_labels.py)."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import numpy as np
import pytest
from matplotlib.figure import Figure

from app.data.series_frame import SeriesFrame
from app.plugin_api.charts.base import SeriesData
from app.data.chart_draft import renderer_class as get_renderer

NAMES = ["Rome", None, "Oslo", "Lima"]
FREE = ("Scatter Plot (3D)", "3D Line Plot", "Quiver 3D")
CHARTS = ("Scatter Plot", "Time Series", "Stem Plot", "Lollipop Chart", "Strip Plot", "Joint Plot", "Ternary Plot",
          "Quiver", "Wind Barbs", "Bar Chart", "Horizontal Bar Chart", *FREE)


def _draw(chart: str, options: dict | None = None, style: dict | None = None, **columns):
    figure = Figure()
    ax = figure.add_subplot(projection="3d" if chart in FREE else None)
    values = [1.0, 2.0, 4.0, 3.0]
    data = {role: values for role in ("x", "y", "z", "a", "b", "c", "u", "v", "w", "X", "Y")}
    data.update({"label": NAMES, **columns})
    renderer = get_renderer(chart)
    wanted = {*renderer.RequiredRoles, "label", *columns} | ({"X"} if "Bar" in chart else set())
    frame = SeriesFrame({role: data[role] for role in data if role in wanted})
    renderer().render_axis(ax, [SeriesData(name="s", df=frame, style=style or {})], options or {})
    figure.savefig(io.BytesIO())
    return ax


def _labels(ax) -> list[str]:
    return [text.get_text() for text in ax.texts if text.get_text() in ("Rome", "Oslo", "Lima")]


@pytest.mark.parametrize("chart", CHARTS)
def test_each_chart_writes_its_rows_labels(chart: str) -> None:
    assert "label" in get_renderer(chart).OptionalRoles
    assert sorted(_labels(_draw(chart))) == ["Lima", "Oslo", "Rome"]


@pytest.mark.parametrize("chart", ["Scatter Plot", "Time Series"])
def test_labels_follow_their_points_through_sorting_and_gaps(chart: str) -> None:
    ax = _draw(chart, style={"sort_x": True}, x=[3.0, 1.0, np.nan, 2.0], y=[30.0, 10.0, 0.0, 20.0],
               label=["c", "a", "gone", "b"])
    assert {text.get_text(): text.xy for text in ax.texts} == {"a": (1, 10), "b": (2, 20), "c": (3, 30)}


def test_along_the_x_axis_each_stays_at_its_x() -> None:
    ax = _draw("Scatter Plot", {"label_position": "x axis", "label_avoid_overlap": True})
    assert [text.xy for text in ax.texts] == [(1, 0), (4, 0), (3, 0)]
    assert all(text.xycoords == ax.get_xaxis_transform() and text.get_rotation() == 90 for text in ax.texts)


def test_dated_points() -> None:
    dates = ["2015-01-02", "2015-01-05", "2015-01-06", "2015-01-07"]
    for chart in ("Scatter Plot", "Time Series"):
        assert _draw(chart, x=dates).texts[0].xy[0] == mdates.date2num(np.datetime64(dates[0]))


def test_numbers_are_written_plain_and_at_most_so_many() -> None:
    assert [t.get_text() for t in _draw("Scatter Plot", label=[1.0, 2.5, np.nan, 3.0]).texts] == ["1", "2.5", "3"]
    assert len(_draw("Scatter Plot", {"label_max": 2}).texts) == 2


def test_overlapping_labels_are_moved_apart() -> None:
    pytest.importorskip("adjustText")
    ax = _draw("Scatter Plot", {"label_avoid_overlap": True}, x=[1.0, 1.0, 1.0, 9.0], y=[1.0, 1.0, 1.0, 9.0])
    boxes = [text.get_window_extent() for text in ax.texts if text.get_text() in ("Rome", "Oslo")]
    assert len(boxes) == 2 and not boxes[0].overlaps(boxes[1])


def test_on_a_bar_the_label_takes_the_place_of_the_value() -> None:
    ax = _draw("Bar Chart", {"value_labels": "center"})
    assert [text.get_text() for text in ax.texts] == ["Rome", "", "Oslo", "Lima"]


def test_the_charts_built_on_the_scatter_do_not_offer_label_options() -> None:
    for chart in ("ECDF", "Q-Q Plot", "P-P Plot"):
        assert "label_position" not in get_renderer(chart).Options

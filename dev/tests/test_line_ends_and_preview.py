"""A series' line ends and corners ("line_cap", "line_join"), and the preview following the line editor."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from app.charts.interaction import InteractionAxisRenderer
from app.charts.scatter import ScatterAxisRenderer
from app.charts.survival import KaplanMeierAxisRenderer
from app.charts.time_series import TimeSeriesAxisRenderer
from app.plugin_api.charts.base import SeriesData

from app.plugin_api.charts.dashes import line_ends, on_off
from app.widgets.chart_properties.series_style_editors import LineStyleEditor


def test_line_ends_name_both_the_solid_and_the_dashed_keyword() -> None:
    assert line_ends({}) == {} and line_ends({"line_cap": "square", "line_join": None}) == {}
    assert line_ends({"line_cap": "Round", "line_join": "bevel"}) == {
        "solid_capstyle": "round", "dash_capstyle": "round", "solid_joinstyle": "bevel", "dash_joinstyle": "bevel"}


def test_on_off_of_names_patterns_and_no_line() -> None:
    assert on_off("-") == () and on_off("none") is None
    assert on_off("--") == tuple(matplotlib.rcParams["lines.dashed_pattern"])
    assert on_off("(0, (5, 2))") == (5.0, 2.0)


def test_the_ends_are_drawn_the_same_in_svg() -> None:
    fig, ax = plt.subplots()
    ax.plot([0, 1, 2], [0, 1, 0], linestyle="--", **line_ends({"line_cap": "round", "line_join": "bevel"}))
    out = io.StringIO()
    fig.savefig(out, format="svg")
    plt.close(fig)
    assert "stroke-linecap: round" in out.getvalue() and "stroke-linejoin: bevel" in out.getvalue()


@pytest.mark.parametrize(("renderer", "columns"), [
    (TimeSeriesAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0)}),
    (ScatterAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0)}),
    (KaplanMeierAxisRenderer, {"time": np.arange(1.0, 7.0), "event": np.ones(6)}),
    (InteractionAxisRenderer, {"x": np.array(["a", "b"] * 3), "y": np.arange(6.0),
                                   "trace": np.array(["g", "g", "h", "h", "g", "h"])}),
])
def test_the_series_line_is_drawn_with_its_ends(renderer, columns) -> None:
    axes = Figure().add_subplot()
    axes._chartlibre_axis_id = 1
    style = {"linestyle": "--", "line_cap": "round", "line_join": "bevel"}
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style=style)], {})
    assert any(line.get_dash_capstyle() == "round" and line.get_dash_joinstyle() == "bevel" for line in axes.lines)


def test_the_editor_loads_and_stores_the_ends(qapp) -> None:
    editor = LineStyleEditor()
    editor.load({"linestyle": "--"})
    assert editor.values()["line_cap"] is None and editor.values()["line_join"] is None
    editor.load({"linestyle": "-", "line_cap": "round", "line_join": "bevel"})
    assert (editor.values()["line_cap"], editor.values()["line_join"]) == ("round", "bevel")
    editor.cap_combo.setCurrentIndex(0)
    assert editor.values()["line_cap"] is None
    editor.set_mode("none")  # Draw as: no line - the block hidden, its ends kept
    assert editor.values()["linestyle"] == "none" and editor.cap_combo.isHidden()


def test_ends_alone_are_not_default(qapp) -> None:
    editor = LineStyleEditor()
    editor.load({"linestyle": "default", "line_cap": "round"})
    assert editor.mode == "default" and editor.values()["line_cap"] == "round"  # Default is the shape's alone


def test_the_preview_follows_the_fields(qapp) -> None:
    from app.widgets.chart_properties.series_preview import SeriesPreview

    editor = LineStyleEditor()
    preview = SeriesPreview(editor.values)
    preview.resize(260, preview.height())
    editor.load({"linestyle": "--", "linewidth": 3.0, "color": "#ff0000"})
    dashed = preview.image()
    middle = [dashed.pixelColor(x, y).name() for x in range(dashed.width()) for y in range(dashed.height())]
    assert "#ff0000" in middle
    editor.cap_combo.setCurrentIndex(editor.cap_combo.findData("round"))
    round_ends = preview.image()
    assert round_ends != dashed
    editor.combo.setCurrentIndex(editor.combo.findData("-"))
    assert preview.image() != round_ends
    editor.set_mode("none")
    empty = preview.image()
    assert len({empty.pixel(x, y) for x in range(empty.width()) for y in range(empty.height())}) == 1  # no line

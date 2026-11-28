"""The marker combo's grid, and a marker by its sides: polygon, star (its inner radius too), asterisk."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from matplotlib.collections import PathCollection
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure
from matplotlib.markers import MarkerStyle
from matplotlib.path import Path
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app.charts.box import BoxAxisRenderer
from app.charts.interaction import InteractionAxisRenderer
from app.charts.scatter import ScatterAxisRenderer
from app.charts.time_series import TimeSeriesAxisRenderer
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.markers import edge_of, is_custom, shape_of, shape_text, to_matplotlib
from app.widgets.chart_properties.series_style_editors import MarkerStyleEditor
from app.widgets.drop_down_controls.marker_combo import CUSTOM, MarkerStyleCombo
from app.widgets.drop_down_controls.style_chooser import PICTURE, SHAPE, STANDARD

STAR = "(5, 1, 0, 0.25)"


def test_shape_texts() -> None:
    assert shape_of("(6, 0)") == (6, 0, 0.0, 0.5) and shape_of(STAR) == (5, 1, 0.0, 0.25)
    for wrong in ("o", "(1, 0)", "(5, 3)", "(5, 0, 0, 0.3)", "(5, 1, 0, 0)", "(5, 1, 0, 2)"):
        assert shape_of(wrong) is None
    assert shape_text(5, 1) == "(5, 1, 0)" and shape_text(5, 1, 0, 0.25) == STAR
    assert shape_text(3, 0, 30, 0.25) == "(3, 0, 30)"  # a polygon has no inner radius


def test_a_star_with_its_own_inner_radius_is_a_path() -> None:
    assert to_matplotlib("(5, 1, 0)") == (5, 1, 0) and is_custom(STAR)
    path = to_matplotlib(STAR)
    assert isinstance(path, Path)
    radii = np.hypot(*path.vertices.T)
    assert np.isclose(radii.max(), 1.0) and np.isclose(radii.min(), 0.25)
    MarkerStyle(path)
    turned = to_matplotlib("(5, 1, 90, 0.25)")
    assert np.allclose(turned.vertices[0], [-1, 0], atol=1e-9)  # counterclockwise, as matplotlib's angle


@pytest.mark.parametrize(("renderer", "columns"), [
    (TimeSeriesAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0)}),
    (ScatterAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0)}),
    (InteractionAxisRenderer, {"x": np.array(["a", "b"] * 3), "y": np.arange(6.0)}),
])
def test_the_star_is_drawn_and_exported(renderer, columns) -> None:
    figure = Figure()
    axes = figure.add_subplot()
    axes._chartlibre_axis_id = 1
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style={"marker": STAR})], {})
    out = io.StringIO()
    figure.savefig(out, format="svg")
    figure.savefig(io.BytesIO(), format="png")
    plt.close("all")
    assert out.getvalue()


@pytest.mark.parametrize("marker", ["★", STAR, "default", "none", "image:missing"])
@pytest.mark.parametrize(("renderer", "columns"), [
    (BoxAxisRenderer, {"group": np.array(["a"] * 8), "value": np.array([1.0, 2, 2, 3, 3, 4, 4, 40])}),
    (InteractionAxisRenderer, {"x": np.array(["a", "b"] * 4), "y": np.arange(8.0)}),
])
def test_charts_that_draw_their_own_points_take_any_series_marker(renderer, columns, marker) -> None:
    figure = Figure()
    axes = figure.add_subplot()
    axes._chartlibre_axis_id = 1
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style={"marker": marker})],
                           {"showfliers": True})
    figure.savefig(io.BytesIO(), format="png")
    assert axes.lines


def test_edge_of_keeps_what_can_be_drawn() -> None:
    assert edge_of({}) == {} and edge_of({"markeredgecolor": "no colour", "markeredgewidth": "x"}) == {}
    assert edge_of({"markeredgecolor": "#ff0000", "markeredgewidth": 0}) == {
        "markeredgecolor": "#ff0000", "markeredgewidth": 0.0}
    assert edge_of({"markeredgewidth": -1}) == {}


EDGE = {"markeredgecolor": "#ff0000", "markeredgewidth": 2.5, "markersize": 9}


def _drawn_edges(axes) -> list[tuple[tuple[float, ...], float]]:
    """(edge colour, width) of every marker drawn, lines and point collections alike."""
    found = [(to_rgb(line.get_markeredgecolor()), float(line.get_markeredgewidth()))
             for line in axes.lines if str(line.get_marker()) not in ("None", "", "_")]
    for points in axes.collections:
        if isinstance(points, PathCollection) and len(points.get_edgecolor()):
            found.append((tuple(points.get_edgecolor()[0][:3]), float(points.get_linewidths()[0])))
    return found


@pytest.mark.parametrize("marker", ["o", "x"])
@pytest.mark.parametrize(("renderer", "columns"), [
    (TimeSeriesAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0)}),
    (TimeSeriesAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0), "color": np.arange(6) % 2}),
    (ScatterAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0)}),
    (ScatterAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0), "color": np.arange(6) % 2}),
    (InteractionAxisRenderer, {"x": np.array(["a", "b"] * 3), "y": np.arange(6.0)}),
    (BoxAxisRenderer, {"group": np.array(["a"] * 8), "value": np.array([1.0, 2, 2, 3, 3, 4, 4, 40])}),
])
def test_the_series_edge_is_drawn(renderer, columns, marker) -> None:
    figure = Figure()
    axes = figure.add_subplot()
    axes._chartlibre_axis_id = 1
    style = {"marker": marker, **EDGE}
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style=style)], {"showfliers": True})
    figure.savefig(io.BytesIO(), format="png")
    assert ((1.0, 0.0, 0.0), 2.5) in _drawn_edges(axes)


def test_the_editor_loads_and_stores_the_edge(qapp) -> None:
    editor = MarkerStyleEditor()
    editor.load({"marker": "o"})
    assert editor.values()["markeredgecolor"] is None and editor.values()["markeredgewidth"] is None
    editor.load({"marker": "o", "markeredgecolor": "#ff0000", "markeredgewidth": 0})
    assert editor.values()["markeredgecolor"] == "#ff0000" and editor.values()["markeredgewidth"] == 0.0
    editor.load({"markeredgewidth": 0})
    assert not editor.default_check.isChecked()
    editor.default_check.setChecked(True)
    assert editor.values()["markeredgewidth"] is None


def test_the_grid_offers_every_entry_and_chooses(qapp) -> None:
    combo = MarkerStyleCombo()
    chosen: list[int] = []
    combo.activated.connect(chosen.append)
    combo.showPopup()
    grid = combo._grid
    assert grid is not None and grid.isVisible() and len(grid.buttons) == combo.count()
    square = combo.findData("s")
    grid.buttons[square].click()
    assert combo.current_marker() == "s" and chosen == [square] and not grid.isVisible()
    combo.showPopup()
    assert combo._grid.buttons[square].isChecked()
    combo.hidePopup()
    assert combo._grid is None


def test_the_arrows_and_return_work_in_the_grid(qapp) -> None:
    combo = MarkerStyleCombo()
    combo.set_current_marker("o")
    combo.showPopup()
    grid = combo._grid
    start = grid.buttons[combo.findData("o")]
    row, column = grid._places[start]
    QTest.keyClick(start, Qt.Key.Key_Right)
    target = next(b for b, place in grid._places.items() if place == (row, column + 1))
    QTest.keyClick(target, Qt.Key.Key_Return)
    assert combo.current_marker() == str(combo.itemData(combo.findData("o") + 1))


def test_the_grid_keeps_custom_last(qapp) -> None:
    combo = MarkerStyleCombo()
    combo.set_current_marker("★")
    combo.showPopup()
    places = combo._grid._places
    custom = combo._grid.buttons[combo.findData(CUSTOM)]
    assert places[custom][0] == max(row for row, _column in places.values())
    combo.hidePopup()


def test_the_shape_choice_builds_and_loads_a_shape(qapp) -> None:
    editor = MarkerStyleEditor()
    chooser = editor.chooser
    editor.load({"marker": "o"})
    editor.default_check.setChecked(False)
    chooser._buttons[SHAPE].setChecked(True)
    assert editor.values()["marker"] == "(5, 1, 0)"
    chooser.shape_fields.inner.setValue(0.25)
    assert editor.values()["marker"] == STAR
    chooser.shape_fields.kind.setCurrentIndex(0)
    chooser.shape_fields.sides.setValue(7)
    assert editor.values()["marker"] == "(7, 0, 0)" and not chooser.shape_fields.inner.isEnabled()
    editor.load({"marker": "(3, 2, 45)"})
    fields = chooser.shape_fields
    assert chooser._buttons[SHAPE].isChecked() and (fields.sides.value(), fields.angle.value()) == (3, 45.0)
    assert editor.values()["marker"] == "(3, 2, 45)"
    chooser._buttons[STANDARD].setChecked(True)
    assert shape_of(editor.values()["marker"]) is None


def test_a_loaded_shape_is_kept_as_written(qapp) -> None:
    editor = MarkerStyleEditor()
    editor.load({"marker": "(5,1)"})
    assert editor.values()["marker"] == "(5,1)" and PICTURE not in editor.chooser._buttons

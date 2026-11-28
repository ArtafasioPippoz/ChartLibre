"""A marker as a path: SVG path data read into a matplotlib Path, and the pad that draws one."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure
from matplotlib.markers import MarkerStyle
from matplotlib.path import Path
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from app.charts.box import BoxAxisRenderer
from app.charts.interaction import InteractionAxisRenderer
from app.charts.scatter import ScatterAxisRenderer
from app.charts.time_series import TimeSeriesAxisRenderer
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.markers import drawn_or, is_custom, to_matplotlib
from app.plugin_api.charts.svg_path import marker_path, parse, points_of, text_of
from app.widgets.chart_properties.series_style_editors import MarkerStyleEditor
from app.widgets.drop_down_controls.marker_combo import MarkerStyleCombo
from app.widgets.drop_down_controls.path_editor import DEFAULT_PATH, PathEditor
from app.widgets.drop_down_controls.style_chooser import CUSTOM, PATH, STANDARD

TRIANGLE = "M50,10 L90,90 L10,90 Z"


def test_lines_absolute_and_relative() -> None:
    absolute = parse("M0,0 L10,0 L10,10 L0,10 Z")
    for same in ("m0 0 l10 0 0 10 -10 0z", "M0 0H10V10H0Z", "M0,0 h10 v10 h-10 z", "M 0 0 10 0 10 10 0 10 Z"):
        path = parse(same)
        assert np.allclose(path.vertices, absolute.vertices) and list(path.codes) == list(absolute.codes)
    assert list(absolute.codes) == [Path.MOVETO, *[Path.LINETO] * 3, Path.CLOSEPOLY]


def test_curves_and_their_mirrored_points() -> None:
    cubic = parse("M0,0 C0,10 10,10 10,0 S20,-10 20,0")
    assert list(cubic.codes).count(Path.CURVE4) == 6 and np.allclose(cubic.vertices[4], [10, -10])
    quadratic = parse("M0,0 Q5,10 10,0 T20,0")
    assert list(quadratic.codes).count(Path.CURVE3) == 4 and np.allclose(quadratic.vertices[3], [15, -10])


def test_arcs() -> None:
    circle = parse("M0,5 A5,5 0 1 1 10,5 A5,5 0 1 1 0,5 Z")
    box = circle.get_extents()
    assert np.allclose([box.x0, box.y0, box.x1, box.y1], [0, 0, 10, 10], atol=1e-6)
    assert np.allclose(np.hypot(*(circle.interpolated(1).vertices[[0, 3, 6, 9, 12]] - 5).T), 5)
    packed = parse("M0,5a5 5 0 1110 0")  # flags written together
    assert np.allclose(packed.vertices[-1], [10, 5]) and packed.get_extents().y0 < 0.01
    assert np.allclose(parse("M0,0 A0,5 0 0 1 10,10").vertices[-1], [10, 10])  # no radius: a line
    assert np.allclose(parse("M0,0 A1,1 0 0 1 10,0").get_extents().height, 5)  # radii enlarged to reach


def test_drawing_on_after_closing() -> None:
    path = parse("M0,0 L10,0 L10,10 Z l-5,0")
    assert list(path.codes)[-2:] == [Path.MOVETO, Path.LINETO] and np.allclose(path.vertices[-1], [-5, 0])


@pytest.mark.parametrize("wrong", ["", "M", "o", "Max", "M0,0", "M0,0 L0,0", "M0,0 L1", "L0,0 1,1", "M0,0 X1,1",
                                   "M0,0 L1,1 Z 2,2", "M0,0 A1 1 0 2 1 5 5", "M0,0 L1e999,1", None, 5])
def test_what_is_not_a_path(wrong) -> None:
    assert parse(wrong) is None and marker_path(wrong) is None


def test_the_marker_is_centred_upright_and_of_the_marker_size() -> None:
    path = marker_path("M100,100 L120,100 L110,140 Z")  # a spike downwards, 20 by 40
    box = path.get_extents()
    assert np.allclose([box.x0, box.y0, box.x1, box.y1], [-0.5, -1, 0.5, 1])
    assert np.allclose(path.vertices[2], [0, -1])  # still pointing down: SVG's y goes down, the chart's up
    MarkerStyle(path)


def test_the_text_is_a_marker() -> None:
    assert is_custom(TRIANGLE) and isinstance(to_matplotlib(TRIANGLE), Path)
    assert isinstance(drawn_or(TRIANGLE, "o"), Path) and drawn_or("M0,0", "o") == "o"
    assert to_matplotlib("M") == "$M$"  # a letter alone stays a letter


def test_corners_and_back() -> None:
    assert points_of(TRIANGLE) == ([(50, 10), (90, 90), (10, 90)], True)
    assert text_of(*points_of(TRIANGLE)) == TRIANGLE
    assert points_of("M0,0 L1.5,2") == ([(0, 0), (1.5, 2)], False)
    assert text_of([(1234.5678, 0)], False) == "M1234.568,0" and text_of([], True) == ""
    assert points_of("M0,0 Q5,5 9,0") is None and points_of("M0,0 L1,1 M2,2 L3,3") is None


@pytest.mark.parametrize(("renderer", "columns"), [
    (TimeSeriesAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0)}),
    (ScatterAxisRenderer, {"x": np.arange(6.0), "y": np.arange(6.0)}),
    (InteractionAxisRenderer, {"x": np.array(["a", "b"] * 3), "y": np.arange(6.0)}),
    (BoxAxisRenderer, {"group": np.array(["a"] * 7), "value": np.array([1.0, 2, 2, 3, 3, 4, 40])}),
])
def test_a_path_marker_is_drawn_and_exported(renderer, columns) -> None:
    figure = Figure()
    axes = figure.add_subplot()
    axes._chartlibre_axis_id = 1
    style = {"marker": "M0,0 C0,10 10,10 10,0 Z", "markersize": 12}
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style=style)], {})
    for kind in ("png", "svg"):
        figure.savefig(io.BytesIO(), format=kind)
    drawn = [line.get_marker() for line in axes.lines] + list(axes.collections)
    assert any(isinstance(item, Path) for item in drawn) or axes.collections
    plt.close("all")


def test_the_combo_names_a_path_and_keeps_its_data(qapp) -> None:
    combo = MarkerStyleCombo()
    assert combo.set_current_marker(TRIANGLE)
    assert combo.current_marker() == TRIANGLE and combo.currentText() == "Path"
    assert not combo.itemIcon(combo.currentIndex()).isNull()


def _pad_editor() -> PathEditor:
    editor = PathEditor()
    editor.resize(220, 280)
    editor.show()
    return editor


def _click(pad, x: float, y: float, button=Qt.MouseButton.LeftButton) -> None:
    QTest.mouseClick(pad, button, pos=pad.to_widget(x, y).toPoint())


def test_the_pad_adds_moves_and_removes_corners(qapp) -> None:
    editor = _pad_editor()
    said: list[str] = []
    editor.changed.connect(said.append)
    assert editor.text() == DEFAULT_PATH and not said
    editor.clear.click()
    assert editor.text() == "" and editor.line.text() == "" and not said
    _click(editor.pad, 20, 20)
    assert not said  # one point draws nothing
    _click(editor.pad, 80, 20)
    _click(editor.pad, 50, 80)
    assert len(said) == 2 and len(editor.pad.points) == 3
    assert np.allclose(editor.pad.points, [(20, 20), (80, 20), (50, 80)], atol=1.0)
    start, end = editor.pad.to_widget(*editor.pad.points[2]).toPoint(), editor.pad.to_widget(50, 60).toPoint()
    QTest.mousePress(editor.pad, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(editor.pad, end)
    QTest.mouseRelease(editor.pad, Qt.MouseButton.LeftButton, pos=end)
    assert len(said) == 3 and np.allclose(editor.pad.points[2], (50, 60), atol=1.0)
    editor.closed.setChecked(False)
    assert not said[-1].endswith("Z") and editor.line.text() == said[-1]
    _click(editor.pad, *editor.pad.points[0], button=Qt.MouseButton.RightButton)
    assert len(editor.pad.points) == 2
    QTest.keyClick(editor.pad, Qt.Key.Key_Backspace)
    assert len(editor.pad.points) == 1 and editor.text() == ""


def test_clicks_stay_inside_the_pad(qapp) -> None:
    editor = _pad_editor()
    editor.clear.click()
    QTest.mouseClick(editor.pad, Qt.MouseButton.LeftButton, pos=QPoint(1, 1))  # (0, 0) means the middle to QTest
    assert editor.pad.points == [(0, 0)]


def test_typed_curves_are_shown_and_not_edited_by_points(qapp) -> None:
    editor = _pad_editor()
    said: list[str] = []
    editor.changed.connect(said.append)
    editor.line.setText("M0,0 Q500,900 900,0 Z")
    editor.line.editingFinished.emit()
    assert said == ["M0,0 Q500,900 900,0 Z"] and not editor.pad.editable and not editor.closed.isEnabled()
    _click(editor.pad, 450, 100)
    editor.grab()
    assert len(said) == 1 and editor.text() == said[0]
    editor.line.setText("M0,0 nonsense")
    editor.line.editingFinished.emit()
    assert len(said) == 1 and editor.line.styleSheet() and editor.text() == said[0]
    editor.clear.click()
    assert editor.pad.editable and editor.closed.isEnabled()
    editor.grab()


def test_the_editor_loads_and_stores_a_path(qapp) -> None:
    editor = MarkerStyleEditor()
    chooser = editor.chooser
    editor.load({"marker": TRIANGLE})
    assert chooser._buttons[PATH].isChecked() and chooser.path_editor.text() == TRIANGLE
    assert editor.values()["marker"] == TRIANGLE
    chooser.path_editor.closed.setChecked(False)
    stored = editor.values()["marker"]
    assert stored == "M50,10 L90,90 L10,90"
    again = MarkerStyleEditor()
    again.load({"marker": stored})
    assert again.values()["marker"] == stored and again.chooser._buttons[PATH].isChecked()
    chooser._buttons[STANDARD].setChecked(True)
    assert parse(editor.values()["marker"]) is None
    chooser._buttons[PATH].setChecked(True)
    assert editor.values()["marker"] == stored  # back to the path last drawn


def test_choosing_path_starts_from_the_arrow(qapp) -> None:
    editor = MarkerStyleEditor()
    editor.load({"marker": "o"})
    editor.chooser._buttons[PATH].setChecked(True)
    assert editor.values()["marker"] == DEFAULT_PATH


def test_a_path_typed_as_custom_stays_there(qapp) -> None:
    editor = MarkerStyleEditor()
    editor.load({"marker": "o"})
    chooser = editor.chooser
    chooser._buttons[CUSTOM].setChecked(True)
    chooser._text.setText(TRIANGLE)
    chooser._typed()
    chooser.sync()
    assert chooser._buttons[CUSTOM].isChecked() and editor.values()["marker"] == TRIANGLE

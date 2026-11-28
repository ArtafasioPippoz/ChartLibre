"""Markers turned by a series' angle or by a column (the "rotation" role), and the arrow in the marker list."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import numpy as np
import pandas as pd
import pytest
from matplotlib.collections import PathCollection
from matplotlib.figure import Figure
from matplotlib.markers import MarkerStyle

from app.charts.scatter import ScatterAxisRenderer
from app.charts.time_series import TimeSeriesAxisRenderer
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.marker_rotation import TurnedPoints, turns
from app.plugin_api.charts.markers import ARROW, to_matplotlib
from app.widgets.chart_properties.series_style_editors import MarkerStyleEditor
from app.widgets.drop_down_controls.marker_combo import MarkerStyleCombo
from app.widgets.drop_down_controls.style_chooser import PATH, STANDARD


def test_the_angles_read() -> None:
    column = pd.Series([0.0, 90.0, np.nan])
    assert turns(None, {}, 3) is None and turns(None, {"marker_rotation": None}, 3) is None
    assert turns(None, {"marker_rotation": 30}, 2).tolist() == [30, 30]
    assert turns(column, {}, 3).tolist() == [0, 90, 0]
    assert turns(column, {"marker_rotation": 45}, 3).tolist() == [0, 90, 0]  # the column wins
    assert turns(column, {"rotation_zero": "up"}, 3).tolist() == [0, -90, 0]
    assert np.allclose(turns(pd.Series([0, np.pi / 2]), {"rotation_units": "radians"}, 2), [0, 90])
    assert np.allclose(turns(pd.Series([10.0, 15.0, 20.0]), {"rotation_units": "scaled"}, 3), [0, 180, 360])
    assert turns(pd.Series([7.0, 7.0]), {"rotation_units": "scaled"}, 2).tolist() == [0, 0]
    assert turns(pd.Series(["north", "30"]), {}, 2).tolist() == [0, 30]


def test_the_compass_arrow_points_up_at_zero() -> None:
    style = {"marker": ARROW, "rotation_zero": "up"}
    assert turns(None, style, 1).tolist() == [90]
    assert turns(pd.Series([0.0, 90.0, np.nan]), style, 3).tolist() == [90, 0, 0]


def _render(renderer, columns, style, options=None):
    figure = Figure()
    axes = figure.add_subplot()
    axes._chartlibre_axis_id = 1
    renderer().render_axis(axes, [SeriesData(name="s", df=pd.DataFrame(columns), style=style)], options or {})
    figure.canvas.draw()
    return figure, axes


def _turned(axes) -> TurnedPoints:
    return next(item for item in axes.collections if isinstance(item, TurnedPoints))


def _base(marker):
    style = MarkerStyle(marker)
    return style.get_path().transformed(style.get_transform())


def _bounds(path):
    box = path.get_extents()
    return [box.x0, box.y0, box.x1, box.y1]


@pytest.mark.parametrize("renderer", [ScatterAxisRenderer, TimeSeriesAxisRenderer])
def test_a_column_turns_each_point(renderer) -> None:
    columns = {"x": np.arange(4.0), "y": np.arange(4.0), "rotation": [0.0, 90.0, 180.0, np.nan]}
    figure, axes = _render(renderer, columns, {"marker": "^", "markersize": 10}, {"show_rolling": False})
    paths = _turned(axes).get_paths()
    x0, y0, x1, y1 = _bounds(_base("^"))
    for path, wanted in zip(paths, ([x0, y0, x1, y1], [-y1, x0, -y0, x1], [-x1, -y1, -x0, -y0], [x0, y0, x1, y1]),
                            strict=True):
        assert np.allclose(_bounds(path), wanted, atol=1e-6)
    out = io.StringIO()
    figure.savefig(out, format="svg")
    assert "<path" in out.getvalue()


@pytest.mark.parametrize("renderer", [ScatterAxisRenderer, TimeSeriesAxisRenderer])
def test_points_of_one_angle_share_a_path_and_the_legend_is_unturned(renderer) -> None:
    columns = {"x": np.arange(2000.0), "y": np.arange(2000.0), "rotation": np.linspace(0, 3600, 2000)}
    _figure, axes = _render(renderer, columns, {"marker": ARROW, "linestyle": "none"}, {"show_rolling": False})
    assert len({id(path) for path in _turned(axes).get_paths()}) <= 360
    handle = axes.get_legend().legend_handles[0] if axes.get_legend() else axes.legend().legend_handles[0]
    drawn = handle.get_paths()[0] if isinstance(handle, PathCollection) else _base(handle.get_marker())
    assert np.allclose(_bounds(drawn), _bounds(_base(to_matplotlib(ARROW))), atol=1e-6)


def test_points_left_out_take_their_angles_along() -> None:
    columns = {"x": np.arange(5.0), "y": [0.0, 1, np.nan, 3, 4], "color": [1.0, np.nan, 3, 4, 5],
               "size": [10.0, 20, 30, np.nan, 50], "rotation": [10.0, 20, 30, 40, 50]}
    _figure, axes = _render(ScatterAxisRenderer, columns, {"marker": "^"})
    collection = _turned(axes)
    offsets = np.ma.asarray(collection.get_offsets())
    drawn = [i for i in range(len(offsets)) if not np.ma.getmaskarray(offsets)[i].any()]
    assert [float(offsets[i, 0]) for i in drawn] == [0, 4]
    for index, angle in zip(drawn, (10, 50), strict=True):
        assert np.allclose(collection.get_paths()[index].vertices[0], _first_turned("^", angle))


def _first_turned(marker: str, angle: float) -> list[float]:
    """Where the marker's first corner is once turned *angle* degrees counterclockwise."""
    x, y = _base(marker).vertices[0]
    turn = np.radians(angle)
    return [x * np.cos(turn) - y * np.sin(turn), x * np.sin(turn) + y * np.cos(turn)]


def test_sorting_and_every_nth_keep_the_angles_with_their_points() -> None:
    columns = {"x": [3.0, 0, 2, 1], "y": [3.0, 0, 2, 1], "rotation": [30.0, 0, 20, 10]}
    for renderer in (ScatterAxisRenderer, TimeSeriesAxisRenderer):
        _figure, axes = _render(renderer, columns, {"marker": "^", "sort_x": True, "markevery": 2},
                                {"show_rolling": False})
        collection = _turned(axes)
        assert collection.get_offsets()[:, 0].tolist() == [0, 2]
        assert np.allclose(collection.get_paths()[1].vertices[0], _first_turned("^", 20))


def test_a_time_series_line_keeps_its_looks_and_shows_no_marker_of_its_own() -> None:
    columns = {"x": np.arange(30.0), "y": np.arange(30.0), "rotation": np.arange(30.0)}
    style = {"marker": "x", "color": "#ff0000", "markersize": 8, "linestyle": "-"}
    _figure, axes = _render(TimeSeriesAxisRenderer, columns, style, {"rolling_window": 3})
    assert all(line.get_markevery() == [] for line in axes.lines)
    collection = _turned(axes)
    assert np.allclose(collection.get_sizes(), 64) and np.allclose(collection.get_edgecolor()[0][:3], [1, 0, 0])
    assert axes.get_legend().legend_handles[0].get_marker() == "x"


def test_a_time_series_coloured_by_a_column_turns_too() -> None:
    columns = {"x": np.arange(4.0), "y": np.arange(4.0), "color": [1.0, 2.5, np.nan, 4.0],
               "rotation": [0.0, 90, 180, 270]}
    _figure, axes = _render(TimeSeriesAxisRenderer, columns, {"marker": "^"}, {"show_rolling": False})
    collection = _turned(axes)
    assert len(collection.get_paths()) == len(collection.get_offsets())


def test_no_rotation_leaves_the_chart_as_it_was() -> None:
    columns = {"x": np.arange(4.0), "y": np.arange(4.0)}
    for renderer in (ScatterAxisRenderer, TimeSeriesAxisRenderer):
        _figure, axes = _render(renderer, columns, {"marker": "^"})
        assert not any(isinstance(item, TurnedPoints) for item in axes.collections)


def test_matplotlibs_own_codes_are_never_drawn_as_text() -> None:
    # "^" (triangle up) and "_" (horizontal line) were turned into the characters "^" and "_".
    for code in (key for key in MarkerStyle.markers if isinstance(key, str) and key.strip()):
        assert to_matplotlib(code) == code


def test_the_arrow_is_in_the_standard_list(qapp) -> None:
    combo = MarkerStyleCombo()
    assert combo.findData(ARROW) >= 0 and combo.itemText(combo.findData(ARROW)) == "Arrow →"
    editor = MarkerStyleEditor()
    editor.load({"marker": ARROW})
    assert editor.chooser._buttons[STANDARD].isChecked() and editor.values()["marker"] == ARROW
    editor.chooser._buttons[PATH].setChecked(True)
    assert editor.chooser.path_editor.text() == ARROW
    editor.load({"marker": "o"})
    index = editor.chooser._shown.findData(ARROW)
    editor.chooser._shown.setCurrentIndex(index)
    editor.chooser._shown.activated.emit(index)
    assert editor.values()["marker"] == ARROW


def test_the_editor_loads_and_stores_the_rotation(qapp) -> None:
    editor = MarkerStyleEditor()
    editor.set_turnable(True)
    editor.load({"marker": "default"})
    assert editor.default_check.isChecked() and editor.angle_spin.isHidden()
    stored = {"marker": "^", "marker_rotation": 12.345, "rotation_units": "radians", "rotation_zero": "up"}
    editor.load(stored)
    assert not editor.angle_spin.isHidden()
    values = editor.values()
    assert {key: values[key] for key in stored} == stored  # untouched: the stored decimals too
    editor.angle_spin.setValue(45.0)
    editor.units_combo.setCurrentIndex(0)
    editor.zero_combo.setCurrentIndex(0)
    values = editor.values()
    assert (values["marker_rotation"], values["rotation_units"], values["rotation_zero"]) == (45.0, None, None)
    editor.angle_spin.setValue(0.0)
    assert editor.values()["marker_rotation"] is None
    editor.load({"marker_rotation": 90})
    assert not editor.default_check.isChecked()
    editor.default_check.setChecked(True)
    assert editor.values()["marker_rotation"] is None
    editor.set_turnable(False)
    editor.load(stored)
    assert editor.angle_spin.isHidden() and editor.units_combo.isHidden() and editor.zero_combo.isHidden()
    assert editor.values()["marker_rotation"] == 12.345  # hidden, kept


def test_a_new_marker_on_turned_points_waits_for_the_render() -> None:
    from app.widgets.chart_panel.panel import _style_steps

    columns = {"x": np.arange(3.0), "y": np.arange(3.0), "rotation": [0.0, 90, 180]}
    _figure, axes = _render(ScatterAxisRenderer, columns, {"marker": "^"})
    assert _style_steps(_turned(axes), {"marker": "s"}, has_points=True, sizes=True) == (False, [])
    shown, steps = _style_steps(_turned(axes), {"markersize": 9}, has_points=True, sizes=True)
    assert shown and len(steps) == 1

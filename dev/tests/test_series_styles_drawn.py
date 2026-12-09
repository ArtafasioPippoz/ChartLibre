"""What of a series' own style each chart draws (SeriesStyles), and Series properties saying where it draws not."""
from __future__ import annotations

import copy
from pathlib import Path

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts.base import BaseAxisRenderer
from app.plugin_api.charts.render_figure import render_figure_from_descriptor
from app.scanners import axis_renderer_scanner
from app.scanners.axis_renderer_scanner import get_renderer, ignored_series_styles, import_class_from_file
from app.widgets.chart_properties.series_properties import SeriesPropertiesWidget
from dev.tests._figure_factory import SHOWCASE_CHART_TYPES, create_renderer_showcase_db

PATTERN = "(0, (9, 4, 1, 4, 1, 4))"
_EDGE = {"linewidth": 3, "edgecolor": "#000000", "edgecolors": "#000000"}
#: What each style is compared on: a line style shows on a line, or on a patch that has an edge, filled or not.
TRIED = {
    "line": ([_EDGE, {**_EDGE, "fill": False}], {"linestyle": PATTERN}),
    "marker": ([{}], {"marker": "p"}),
}


@pytest.fixture(scope="module")
def showcase(tmp_path_factory: pytest.TempPathFactory):
    path = tmp_path_factory.mktemp("styles") / "styles.dhub"
    figures = create_renderer_showcase_db(path, n_points=400)
    repo = SqliteRepo(db_path=path)
    yield repo, figures
    repo.close()


def _pixels(repo, descriptor, style: dict) -> np.ndarray:
    wanted = copy.deepcopy(descriptor)
    for axis in wanted.axes:
        for series in axis.series:
            kept = {key: value for key, value in (series.options or {}).items()
                    if key not in ("markersize", "linewidth")}
            series.options = {**kept, "linestyle": "default", "marker": "default", **style}
    figure = Figure(figsize=(6, 4), dpi=80)
    canvas = FigureCanvasAgg(figure)
    np.random.seed(0)
    render_figure_from_descriptor(figure=figure, descriptor=wanted, repo=repo)
    canvas.draw()
    return np.asarray(canvas.buffer_rgba()).copy()


@pytest.mark.parametrize("chart", SHOWCASE_CHART_TYPES)
def test_a_chart_draws_what_it_says(qapp, showcase, monkeypatch, chart) -> None:
    # adjustText, where installed, places labels differently from one drawing to the next.
    text = import_class_from_file(get_renderer("Text"))  # the class the application loads, from its file
    monkeypatch.setitem(text.render_axis.__globals__, "_adjust_text_function", lambda: None)
    repo, figures = showcase
    descriptor = repo.load_figure_descriptor(figure_id=figures[chart])
    drawn = {name for name, (bases, change) in TRIED.items()
             if any((_pixels(repo, descriptor, {**base, **change}) != _pixels(repo, descriptor, base)).any()
                    for base in bases)}
    assert drawn == {"line", "marker"} - ignored_series_styles(chart)


def test_what_is_ignored() -> None:
    assert ignored_series_styles("Scatter Plot") == set() == ignored_series_styles("Timeline")
    assert ignored_series_styles("Bar Chart") == {"marker"}
    assert ignored_series_styles("Violin Plot") == {"line", "marker"} == ignored_series_styles("Radar Chart")
    assert ignored_series_styles("Triangular Mesh") == {"line"}
    assert ignored_series_styles("Text") == {"line", "marker"}
    assert ignored_series_styles("No such chart") == set()


def test_another_s_chart_is_taken_at_its_word_only(monkeypatch, tmp_path: Path) -> None:
    class Quiet(BaseAxisRenderer):
        pass

    class Says(BaseAxisRenderer):
        SeriesStyles = ("line",)

    entry = {"value": "Mine", "path": str(tmp_path / "mine.py")}
    monkeypatch.setattr(axis_renderer_scanner, "renderers", [*axis_renderer_scanner.renderers, entry])
    for renderer, ignored in ((Quiet, set()), (Says, {"marker"})):
        monkeypatch.setattr(axis_renderer_scanner, "import_class_from_file", lambda _e, found=renderer: found)
        assert ignored_series_styles("Mine") == ignored


def _panel(repo, chart: str) -> SeriesPropertiesWidget:
    figure = int(repo.create_figure_descriptor(name=chart))
    axis = int(repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type=chart, title="t", x_label="x",
                                           y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="s", sql_query="select 1 as x, 2 as y",
                                  roles={"x": "x", "y": "y"}, style={})
    panel = SeriesPropertiesWidget()
    panel.set_connected_figure(repo, figure, None)
    return panel


@pytest.mark.parametrize(("chart", "line", "marker"), [
    ("Scatter Plot", False, False), ("Bar Chart", False, True), ("Violin Plot", True, True),
    ("Kaplan-Meier", False, True), ("Strip Plot", True, False),
])
def test_the_panel_says_so(qapp, repo, chart, line, marker) -> None:
    panel = _panel(repo, chart)
    for editor, said in ((panel._line_editor, line), (panel._marker_editor, marker)):
        assert editor.form.isRowVisible(editor.ignored_note) == said
        assert bool(editor.ignored_note.text()) == said
    panel._clear_series_fields()
    assert not panel._line_editor.ignored_note.text() and not panel._marker_editor.ignored_note.text()


def test_a_scatter_keeps_its_points_when_a_line_is_set(qapp, monkeypatch) -> None:
    """Issue #43: a scatter's series with no marker and no line of its own is drawn with the style's marker; the
    Marker block shows it as Default and keeps it, so a line set in Series properties no longer takes the points
    away. A series with a line and no marker (an analysis' curve) is left as it is."""
    from types import SimpleNamespace

    from matplotlib.collections import PathCollection

    from app.charts.scatter import ScatterAxisRenderer
    from app.data.series_frame import SeriesFrame
    from app.plugin_api.charts.base import SeriesData

    widget = SeriesPropertiesWidget()
    seen: list[dict] = []
    widget.series_options_requested.connect(seen.append)
    chart = {"type": "Scatter Plot"}
    monkeypatch.setattr(widget, "_chart_type_of", lambda _series_id: chart["type"])

    widget._load_series_descriptor(SimpleNamespace(id=1, options={}, sql_query=""))
    assert widget._marker_editor.default_check.isChecked()
    assert widget._line_editor.none_check.isChecked()  # absent: no line
    widget._line_editor.none_check.setChecked(False)  # a line: a solid one, shown in the box
    widget._emit_series_options_requested()
    style = {key: value for key, value in seen[-1].items() if value is not None}
    assert style["marker"] == "default" and style["linestyle"] == "-"
    ax = Figure().add_subplot()
    frame = SeriesFrame({"x": [1.0, 2.0, 3.0], "y": [1.0, 2.0, 3.0]})
    ScatterAxisRenderer().render_axis(ax, [SeriesData(name="s", df=frame, style=style)], {})
    assert any(isinstance(a, PathCollection) for a in ax.collections) and ax.lines  # points and the line

    for chart["type"], options in (("Scatter Plot", {"linestyle": "-"}), ("Line Chart", {})):
        widget._load_series_descriptor(SimpleNamespace(id=1, options=options, sql_query=""))
        widget._emit_series_options_requested()
        assert seen[-1]["marker"] is None  # nothing added: no marker, as before


def test_the_marker_edge_can_be_the_fill(qapp) -> None:
    """Issue #43: Marker > Edge "Same as the fill" - stored as matplotlib's "face", read back, and drawn on a
    scatter's points in the colour of each one, whatever edge the style gives them."""
    from matplotlib import rc_context
    from matplotlib.colors import to_hex

    from app.charts.scatter import ScatterAxisRenderer
    from app.data.series_frame import SeriesFrame
    from app.plugin_api.charts.base import SeriesData
    from app.widgets.chart_properties.series_style_editors import MarkerStyleEditor

    editor = MarkerStyleEditor(None)
    editor.load({"marker": "o", "markeredgecolor": "face"})
    assert editor.edge_combo.currentText() == "Same as the fill"
    assert editor.values()["markeredgecolor"] == "face"
    style = {"marker": "o", "markeredgecolor": "face", "markeredgewidth": 2.0}
    with rc_context({"scatter.edgecolors": "black"}):
        ax = Figure().add_subplot()
        frame = SeriesFrame({"x": [1.0, 2.0, 3.0], "y": [1.0, 2.0, 3.0], "color": ["red", "blue", "red"]})
        ScatterAxisRenderer().render_axis(ax, [SeriesData(name="s", df=frame, style=style)], {})
        points = ax.collections[0]
        Figure.draw_without_rendering(ax.figure)
        assert [to_hex(c) for c in points.get_edgecolors()] == [to_hex(c) for c in points.get_facecolors()]
        assert to_hex(points.get_facecolors()[0]) == "#ff0000"


def test_no_line_and_no_marker_in_one_click(qapp, monkeypatch) -> None:
    """Issue #43: the Line and Marker blocks have a None box beside Default - one or the other. No line keeps the
    series" colour hidden with the rest; either reads back from what it stored; unticked, the block
    starts from something drawn."""
    from types import SimpleNamespace

    from matplotlib.colors import to_hex

    from app.charts.scatter import ScatterAxisRenderer
    from app.data.series_frame import SeriesFrame
    from app.plugin_api.charts.base import SeriesData

    widget = SeriesPropertiesWidget()
    seen: list[dict] = []
    widget.series_options_requested.connect(seen.append)
    monkeypatch.setattr(widget, "_chart_type_of", lambda _series_id: "Scatter Plot")
    line, marker = widget._line_editor, widget._marker_editor
    widget._load_series_descriptor(SimpleNamespace(
        id=1, options={"marker": "s", "linestyle": "--", "color": "#ff0000"}, sql_query=""))

    line.none_check.setChecked(True)
    assert not line.default_check.isChecked() and not line.form.isRowVisible(line.colour_combo)
    assert not line.form.isRowVisible(line.width_spin)
    widget._emit_series_options_requested()
    assert seen[-1]["linestyle"] == "none" and seen[-1]["color"] == "#ff0000"  # "none" when it was a line
    style = {key: value for key, value in seen[-1].items() if value is not None}
    ax = Figure().add_subplot()
    frame = SeriesFrame({"x": [1.0, 2.0, 3.0], "y": [1.0, 2.0, 3.0]})
    ScatterAxisRenderer().render_axis(ax, [SeriesData(name="s", df=frame, style=style)], {})
    assert not ax.lines and to_hex(ax.collections[0].get_facecolors()[0]) == "#ff0000"  # red points, no line

    widget._load_series_descriptor(SimpleNamespace(id=1, options=style, sql_query=""))
    assert line.none_check.isChecked() and not marker.none_check.isChecked()
    line.default_check.setChecked(True)
    assert not line.none_check.isChecked()

    widget._load_series_descriptor(SimpleNamespace(id=1, options={"marker": "s", "linestyle": "-"}, sql_query=""))
    marker.none_check.setChecked(True)
    widget._emit_series_options_requested()
    assert seen[-1]["marker"] == "" and seen[-1]["markersize"] is None
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"marker": "", "linestyle": "-"}, sql_query=""))
    assert marker.none_check.isChecked() and not marker.form.isRowVisible(marker.size_spin)
    marker.none_check.setChecked(False)
    widget._emit_series_options_requested()
    assert seen[-1]["marker"] == "o"  # a marker drawn again, not "none" stored once more


def test_no_line_and_no_marker_draw_nothing(qapp) -> None:
    """Issue #43: a scatter series with No line and No marker both ticked draws nothing; an older series with an
    empty line and marker still draws the style's points."""
    from app.charts.scatter import ScatterAxisRenderer
    from app.data.series_frame import SeriesFrame
    from app.plugin_api.charts.base import SeriesData

    frame = SeriesFrame({"x": [1.0, 2.0, 3.0], "y": [1.0, 2.0, 3.0]})
    for style, drawn in (({"linestyle": "none", "marker": ""}, 0), ({"linestyle": "", "marker": ""}, 1)):
        ax = Figure().add_subplot()
        ScatterAxisRenderer().render_axis(ax, [SeriesData(name="s", df=frame, style=style)], {})
        assert len(ax.collections) == drawn and not [line for line in ax.lines if line.get_xdata().size]


def test_the_line_preview_shows_its_corners(qapp) -> None:
    """Sharp and Round corners differ in the preview of the line: an open bend drew them alike."""
    from app.widgets.chart_properties.series_style_editors import LinePreview

    def grab(join: str):
        preview = LinePreview(lambda: ("-", 2.6, "#1f77b4", "", join), None)
        preview.resize(520, preview.height())
        return preview.grab().toImage()

    sharp, round_ = grab("miter"), grab("round")
    assert sum(sharp.pixel(x, y) != round_.pixel(x, y)
               for x in range(sharp.width()) for y in range(sharp.height())) > 10


def test_same_colour_as_the_line_takes_the_edge_too(qapp) -> None:
    """Issue #43: ticking Same colour as the line sets the markers' edge to Same as the fill, so the edge follows
    the line too; it can be chosen again afterwards."""
    from app.widgets.chart_properties.series_style_editors import MarkerStyleEditor

    editor = MarkerStyleEditor(None)
    editor.load({"marker": "o", "markercolor": "red", "markeredgecolor": "darkred"})
    assert not editor.same_colour_check.isChecked()
    editor.same_colour_check.setChecked(True)
    values = editor.values()
    assert values["markeredgecolor"] == "face" and not values["markercolor"]
    assert not editor.edge_combo.isEnabled()
    editor.load({"marker": "o", "markeredgecolor": "darkred"})  # loaded with the box ticked: the edge follows
    assert editor.same_colour_check.isChecked() and editor.edge_combo.currentText() == "Same as the fill"
    assert editor.values()["markeredgecolor"] == "face"
    editor.load({"marker": "o"})  # no edge of its own: none written
    assert editor.values()["markeredgecolor"] is None
